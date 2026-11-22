(function (root) {
  'use strict';

  // Paper-ledger statistics (虚拟持仓统计). Read-only: R is the ledger's own ret_r from the run engine.
  // Used by the live-monitor panel now and by the Model Review mode later.
  const EXIT_NAMES = {
    leg2_ma20_cross: ['MA20 trail exit', '二仓破MA20止盈'],
    stagnant_no2r_48: ['Stagnant 48b (<2R)', '48根未达2R清理'],
    stagnant_no2r_36: ['Stagnant 36b (<2R)', '36根未达2R清理'],
    leg2_ma10_cross_post48: ['Post-48b MA10 exit', '48根后破MA10止盈'],
    leg2_decel_or_ma20: ['Decel / MA20 exit', '减速或破MA20止盈'],
    sl_normal: ['Stop hit', '止损/锁利线'],
    sl_gap: ['Gap stop', '跳空止损'],
    sl_intrabar_retrace: ['Same-bar pullback', '柱内回撤'],
    mfe_decel_exit: ['MFE stall exit', 'MFE 减速止盈'],
    trailing_profit_stop: ['Trailing stop', '移动锁利'],
    time: ['Held max bars', '持满根数'],
    open: ['Open', '持仓中'],
  };
  const SUB_BRANCH_NAMES = {
    L0_Base: 'L0_Base 基础同步拐头',
    Min3_5MA: 'Min3_5MA 深扇区3参数耦合',
    M35_Unlock: 'M35_Unlock 大周期MA35托底',
    Trumpet20_35: 'Trumpet20_35 大周期喇叭口',
  };
  const WINDOW_DAYS = { '7d': 7, '30d': 30, '90d': 90, '180d': 180 };
  // Forward start: the shadow ledgers' forward_freeze_date (data.shadow), else this default (D-56, 2026-11-09).
  const FORWARD_SINCE_DEFAULT = '2026-11-09';
  const PAGE = 100;
  let shownLimit = PAGE;
  let shadowSort = { key: null, direction: 'default' };
  let selectedStrategy = '__main__';
  function selectStrategy(name) {
    const next = name || '__main__';
    if (next !== selectedStrategy) {
      Object.assign(filters, { scope: 'forward', dir: 'all', status: 'all', pair: 'all', symbol: 'all', branch: 'all', window: 'all', from: '', to: '', account: 'all', basis: next === '__main__' ? 'net' : 'net2', curve: 'pct' });
    }
    selectedStrategy = next;
    shownLimit = PAGE;
  }
  function sortedShadowRows(rows) {
    if (shadowSort.direction === 'default') return rows;
    return rows.map((row, index) => ({ row, index })).sort((a, b) => {
      const av = a.row[shadowSort.key], bv = b.row[shadowSort.key];
      const af = av != null && av !== '' && Number.isFinite(Number(av));
      const bf = bv != null && bv !== '' && Number.isFinite(Number(bv));
      if (af !== bf) return af ? -1 : 1;
      if (!af) return a.index - b.index;
      return (shadowSort.direction === 'asc' ? Number(av) - Number(bv) : Number(bv) - Number(av)) || a.index - b.index;
    }).map(x => x.row);
  }
  function advanceShadowSort(key) {
    shadowSort = key !== shadowSort.key ? { key, direction: 'asc' } : {
      key, direction: shadowSort.direction === 'default' ? 'asc' : shadowSort.direction === 'asc' ? 'desc' : 'default',
    };
  }
  const sortLabel = key => shadowSort.key === key ? (shadowSort.direction === 'asc' ? ' ↑' : shadowSort.direction === 'desc' ? ' ↓' : ' ↕') : ' ↕';
  const sortAria = key => shadowSort.key === key ? (shadowSort.direction === 'asc' ? 'ascending' : shadowSort.direction === 'desc' ? 'descending' : 'none') : 'none';
  const filters = {
    scope: 'forward',
    dir: 'all', status: 'all', pair: 'all', symbol: 'all',
    branch: 'all', window: 'all', from: '', to: '',
    account: 'all', basis: 'net', curve: 'pct',
  };
  const esc = v => String(v ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const fmtR = r => (r == null || !Number.isFinite(Number(r))) ? '—' : `${r >= 0 ? '+' : ''}${Number(r).toFixed(2)}R`;
  const exitName = reason => EXIT_NAMES[reason] || [reason || '—', reason || '—'];
  const branchName = b => SUB_BRANCH_NAMES[b] || (b || 'L0_Base');
  const shortSymbol = s => String(s || '').replace('KQ.i@', '');
  const rOf = (r, basis = filters.basis) => { const value = basis === 'net2' ? r?.net2t_ret_r : basis === 'net' ? r?.net_ret_r : r?.ret_r; return value == null || value === '' ? NaN : Number(value); };
  const fmtPct = v => (v == null || !Number.isFinite(Number(v))) ? '—' : `${v >= 0 ? '+' : ''}${Number(v).toFixed(2)}%`;
  // Return %: R x recorded engine risk / entry price (no leverage); older records fall back to initial stop distance.
  // Without a stop price, fall back to the plain price move (gross only).
  function pctOf(r, basis = filters.basis) {
    const entry = Number(r?.entry_price), rv = rOf(r, basis);
    if (r?.entry_price == null || r.entry_price === '' || !Number.isFinite(entry) || !(entry > 0)) return NaN;
    const hasRisk = r != null && Object.prototype.hasOwnProperty.call(r, 'risk_points');
    const sl = r?.sl_price == null || r.sl_price === '' ? NaN : Number(r.sl_price);
    const risk = hasRisk ? Number(r.risk_points) : Math.abs(entry - sl);
    if (hasRisk && (r.risk_points == null || r.risk_points === '' || !Number.isFinite(risk) || risk <= 0)) return NaN;
    if (Number.isFinite(risk) && risk > 0 && Number.isFinite(rv)) return rv * risk / entry * 100;
    if (basis !== 'gross') return NaN;
    const px = Number(r?.status === 'closed' ? r?.exit_price : (r?.last_price ?? r?.exit_price));
    return Number.isFinite(px) ? (r?.direction === 'short' ? -1 : 1) * (px - entry) / entry * 100 : NaN;
  }

  const forwardSince = data => String(data?.shadow?.forward_freeze_date || FORWARD_SINCE_DEFAULT).slice(0, 10);
  // Forward = entered on/after the forward start day; replay = the history before it.
  function scopeRows(rows, scope, since) {
    if (scope === 'forward') return rows.filter(r => String(r.entry_dt || '').slice(0, 10) >= since);
    if (scope === 'replay') return rows.filter(r => String(r.entry_dt || '').slice(0, 10) < since);
    return rows;
  }
  // 🛡️+2R tag only when the trade really reached +2R (leg1_closed is set on almost every row and is not that).
  const reached2R = r => Number(r.best_fav_r) >= 2;

  function filterRows(rows, f = filters) {
    const list = rows || [];
    let cutoffTs = null;
    if (f.window && WINDOW_DAYS[f.window] && list.length) {
      let maxTs = 0;
      for (const r of list) {
        const t = Number(r.exit_time || r.entry_time || 0);
        if (t > maxTs) maxTs = t;
      }
      if (maxTs > 0) cutoffTs = maxTs - WINDOW_DAYS[f.window] * 86400;
    }
    return list.filter(r => {
      if (f.dir && f.dir !== 'all' && r.direction !== f.dir) return false;
      if (f.status && f.status !== 'all' && r.status !== f.status) return false;
      if (f.pair && f.pair !== 'all' && r.pair !== f.pair) return false;
      if (f.symbol && f.symbol !== 'all' && r.symbol !== f.symbol) return false;
      if (f.branch && f.branch !== 'all' && (r.sub_branch || 'L0_Base') !== f.branch) return false;
      if (f.account === 'unified' && r.in_unified === false) return false;
      if (cutoffTs != null && Number(r.entry_time || 0) < cutoffTs) return false;
      const dtStr = String(r.entry_dt || '').slice(0, 10);
      if (f.from && dtStr && dtStr < f.from) return false;
      if (f.to && dtStr && dtStr > f.to) return false;
      return true;
    });
  }

  // Closed trades with a numeric R; a win is R > 0.
  function stats(rows, basis = filters.basis) {
    const closed = (rows || []).filter(r => r.status === 'closed' && Number.isFinite(rOf(r, basis)));
    const n = closed.length, wins = closed.filter(r => rOf(r, basis) > 0).length;
    const sum = closed.reduce((a, r) => a + rOf(r, basis), 0);
    const pcts = closed.map(r => pctOf(r, basis)).filter(Number.isFinite), sumPct = pcts.reduce((a, v) => a + v, 0);
    return { n, wins, win: n ? wins / n : 0, avg: n ? sum / n : 0, sum, avgPct: pcts.length ? sumPct / pcts.length : 0, sumPct };
  }

  function groupStats(rows, keyFn, basis = filters.basis) {
    const groups = new Map();
    for (const r of rows || []) {
      if (r.status !== 'closed') continue;
      const k = keyFn(r);
      if (!groups.has(k)) groups.set(k, []);
      groups.get(k).push(r);
    }
    return [...groups.entries()].map(([k, list]) => [k, stats(list, basis)]).sort((a, b) => b[1].n - a[1].n);
  }

  // Cumulative R (or %, unit 'pct') of closed trades ordered by exit time, plus the largest peak-to-trough drop.
  function equity(rows, basis = filters.basis, unit = 'r') {
    const val = r => unit === 'pct' ? pctOf(r, basis) : rOf(r, basis);
    const closed = (rows || []).filter(r => r.status === 'closed' && Number.isFinite(val(r)))
      .slice().sort((a, b) => (a.exit_time || 0) - (b.exit_time || 0));
    let cum = 0, peak = 0, maxDD = 0;
    const points = closed.map(r => {
      cum += val(r);
      peak = Math.max(peak, cum);
      maxDD = Math.max(maxDD, peak - cum);
      return { t: r.exit_time, v: cum };
    });
    return { points, maxDD };
  }

  function equitySvg(points, fmt = fmtR) {
    if (!points.length) return '<div class="empty-copy">当前筛选条件下暂无已平仓交易</div>';
    const W = 900, H = 200, padL = 12, padR = 12, padT = 16, padB = 18;
    const vals = points.map(p => p.v), mn = Math.min(0, ...vals), mx = Math.max(0, ...vals);
    const span = (mx - mn) || 1;
    const y = v => padT + (mx - v) / span * (H - padT - padB);
    const x = i => padL + i * (W - padL - padR) / Math.max(1, points.length - 1);
    const path = points.map((p, i) => (i ? 'L' : 'M') + x(i).toFixed(1) + ',' + y(p.v).toFixed(1)).join('');
    const yZero = y(0);
    const area = `${path} L${x(points.length - 1).toFixed(1)},${yZero.toFixed(1)} L${x(0).toFixed(1)},${yZero.toFixed(1)} Z`;
    const last = points[points.length - 1].v;
    const lastX = x(points.length - 1), lastY = y(last);
    const strokeCol = last >= 0 ? '#2563eb' : '#dc2626';
    const fillCol = last >= 0 ? 'rgba(37,99,235,0.10)' : 'rgba(220,38,38,0.10)';
    return `<svg class="pl-equity" viewBox="0 0 ${W} ${H}" role="img" aria-label="Equity curve">
      <line x1="${padL}" x2="${W - padR}" y1="${yZero.toFixed(1)}" y2="${yZero.toFixed(1)}" stroke="#cbd5e1" stroke-dasharray="4 3"/>
      <text x="${padL + 2}" y="${Math.max(11, padT - 3)}" font-size="10" fill="#64748b">Max ${fmt(mx)}</text>
      <text x="${padL + 2}" y="${H - 4}" font-size="10" fill="#64748b">Min ${fmt(mn)}</text>
      <path d="${area}" fill="${fillCol}"/>
      <path d="${path}" fill="none" stroke="${strokeCol}" stroke-width="2.2" stroke-linejoin="round"/>
      <circle cx="${lastX.toFixed(1)}" cy="${lastY.toFixed(1)}" r="3.5" fill="${strokeCol}"/>
      <text x="${(lastX - 6).toFixed(1)}" y="${Math.max(14, lastY - 7).toFixed(1)}" text-anchor="end" font-size="11.5" font-weight="700" fill="${strokeCol}">${fmt(last)}</text></svg>`;
  }

  function groupTable(title, zh, groups) {
    return `<div class="pl-group"><div class="pl-group-title">${title} <span class="pl-zh">${zh}</span></div>
      <table class="lm-pos-table"><thead><tr><th></th><th>n</th><th>Win 胜率</th><th>Avg 平均</th><th title="平均收益率">Avg % 平均%</th><th>Sum 合计</th><th title="合计收益率">Sum % 合计%</th></tr></thead><tbody>
      ${groups.map(([k, s]) => `<tr><td>${esc(k)}</td><td>${s.n}</td><td>${(s.win * 100).toFixed(0)}%</td>
        <td class="${s.avg >= 0 ? 'up' : 'down'}">${fmtR(s.avg)}</td><td class="${s.avgPct >= 0 ? 'up' : 'down'}">${fmtPct(s.avgPct)}</td>
        <td class="${s.sum >= 0 ? 'up' : 'down'}">${fmtR(s.sum)}</td><td class="${s.sumPct >= 0 ? 'up' : 'down'}">${fmtPct(s.sumPct)}</td></tr>`).join('')}
      </tbody></table></div>`;
  }

  function renderIncubatorSection(incData) {
    const strats = Array.isArray(incData?.strategies) ? incData.strategies : [];
    const sigs = Array.isArray(incData?.signals) ? incData.signals : [];
    const updated = incData?.updated_at ? String(incData.updated_at).slice(0, 16).replace('T', ' ') : '—';
    const sigList = [...sigs].sort((a, b) => Number(b?.signal_time || 0) - Number(a?.signal_time || 0));
    const recent = sigList.slice(0, 30);

    const rowsHtml = strats.map(st => {
      const sid = String(st?.id || '');
      const fwdClosed = sigList.filter(s => s && s.strategy_id === sid && s.is_forward && (s.model?.status || s.result?.status) === 'closed');
      const winN = fwdClosed.filter(s => Number(s.result?.net_2t_r ?? s.model?.net_2t_r) > 0).length;
      const winPct = fwdClosed.length ? ((winN / fwdClosed.length) * 100).toFixed(1) + '%' : '—';
      const netR = Number(st?.forward_net_r || 0);
      const net2tR = Number(st?.forward_net_2t_r || 0);
      return `<tr>
        <td><b>${esc(st?.label || sid)}</b> <span class="pl-zh">(${esc(sid)})</span></td>
        <td>${esc(st?.start_date || '—')}</td>
        <td>${esc(Array.isArray(st?.timeframes) ? st.timeframes.join(',') : '—')}</td>
        <td>${esc(st?.exit_scheme || '—')}</td>
        <td>${Number(st?.forward_closed || 0)}</td>
        <td>${Number(st?.forward_open || 0)}</td>
        <td>${winPct}</td>
        <td class="${netR >= 0 ? 'up' : 'down'}">${fmtR(netR)}</td>
        <td class="${net2tR >= 0 ? 'up' : 'down'}"><b>${fmtR(net2tR)}</b></td>
      </tr>`;
    }).join('');

    const recentHtml = recent.length ? `<details class="pl-incubator-trades"><summary>最近预备役信号明细（显示 ${recent.length} / ${sigList.length}，最新在上）</summary>
      <table class="lm-pos-table pl-trades">
        <thead><tr><th>策略</th><th>品种</th><th>周期</th><th>方向</th><th>触发时间</th><th>区间</th><th>状态/离场</th><th>净R</th><th>扣2跳R</th><th>操作</th></tr></thead>
        <tbody>${recent.map((s, idx) => {
          const isLong = s.direction === 'long';
          const status = s.model?.status || s.result?.status || 'open';
          const rVal = s.result?.R ?? s.model?.R;
          const r2t = s.result?.net_2t_r ?? s.model?.net_2t_r;
          const reason = status === 'open' ? (s.model?.reason === 'pending_open' ? '待成交' : '持仓中') : (exitName(s.model?.reason)[1] || exitName(s.model?.reason)[0]);
          return `<tr>
            <td>${esc(s.label || s.strategy_id || '—')}</td>
            <td>${esc(shortSymbol(s.symbol))}</td>
            <td>${esc(s.micro_tf || '—')}</td>
            <td><span class="mr-dir ${isLong ? 'long' : 'short'}">${isLong ? '多' : '空'}</span></td>
            <td>${esc(s.trigger_dt || '—')}</td>
            <td>${s.is_forward ? '前向' : '滚动'}</td>
            <td>${esc(reason)}</td>
            <td class="${Number(rVal) >= 0 ? 'up' : 'down'}">${rVal != null ? fmtR(rVal) : '—'}</td>
            <td class="${Number(r2t) >= 0 ? 'up' : 'down'}">${r2t != null ? fmtR(r2t) : '—'}</td>
            <td><button type="button" class="quiet-btn" data-pl-inc-idx="${idx}">看图</button></td>
          </tr>`;
        }).join('')}</tbody>
      </table>
    </details>` : '';

    const bodyHtml = strats.length
      ? `<table class="lm-pos-table">
          <thead><tr><th>预备役策略</th><th>上线日</th><th>周期</th><th>离场尺</th><th>前向已平</th><th>前向持仓</th><th>胜率 (扣2跳)</th><th>前向净R</th><th>前向扣2跳净R</th></tr></thead>
          <tbody>${rowsHtml}</tbody>
        </table>${recentHtml}`
      : `<div class="pl-zh">当前暂无活跃预备役策略（可将插件 .py 放入 live_monitor/incubator/strategies/ 后运行 runner.py --once 或等待监控周期自动扫描）。</div>`;

    return {
      recent,
      html: `<details class="pl-group pl-incubator" open>
        <summary class="pl-group-title">🧪 预备役前向观察区 <span class="pl-zh">Incubator（${strats.length} 个活跃策略 · 与正式影子隔离 · 更新 ${esc(updated)}）</span></summary>
        ${bodyHtml}
      </details>`,
    };
  }

  function render(container, data, handlers = {}) {
    if (!container) return;
    if (!data) { container.innerHTML = '<div class="empty-copy">正在读取虚拟持仓…</div>'; return; }
    const since = forwardSince(data);
    const sh = data.shadow;
    const strategyNames = [...new Set([...Object.values(sh?.scopes || {}).flat().map(x => x.name), ...Object.keys(sh?.review_memberships || {})].filter(Boolean))];
    const available = Boolean(sh?.review_memberships || strategyNames.length) && typeof handlers.loadStrategy === 'function';
    if (!available || (selectedStrategy !== '__main__' && !strategyNames.includes(selectedStrategy))) selectStrategy('__main__');
    const detailsEnabled = available && selectedStrategy !== '__main__';
    if (detailsEnabled) {
      data.strategyDetails ||= {};
      if (!data.strategyDetails[selectedStrategy]) {
        const name = selectedStrategy;
        data.strategyDetails[name] = { loading: true };
        Promise.resolve().then(() => handlers.loadStrategy(name)).then(detail => { data.strategyDetails[name] = detail; if (selectedStrategy === name && container.isConnected !== false) render(container, data, handlers); }).catch(err => { data.strategyDetails[name] = { error: String(err.message || err) }; if (selectedStrategy === name && container.isConnected !== false) render(container, data, handlers); });
      }
    }
    if (!detailsEnabled && filters.basis === 'net2') filters.basis = 'net';
    const detail = detailsEnabled ? data.strategyDetails[selectedStrategy] : null;
    const forward = detailsEnabled ? (detail?.scopes?.forward || []) : scopeRows(data.rows || [], 'forward', since);
    const replay = detailsEnabled ? (detail?.scopes?.replay || []) : scopeRows(data.rows || [], 'replay', since);
    // Replay is the rolling history before the common forward start; the two scopes are disjoint.
    const scoped = filters.scope === 'forward' ? forward : filters.scope === 'replay' ? replay : [...replay, ...forward];
    const all = scoped, rows = filterRows(all), s = stats(rows), eq = equity(rows), eqPct = equity(rows, filters.basis, 'pct');
    const pairs = [...new Set(all.map(r => r.pair).filter(Boolean))].sort(), symbols = [...new Set(all.map(r => r.symbol).filter(Boolean))].sort();
    const branches = [...new Set(all.map(r => r.sub_branch || 'L0_Base'))].sort();
    const mv = data.model_version || {};
    const seg = (key, val, en, zh) => `<button type="button" class="lm-subtab-btn ${filters[key] === val ? 'active' : ''}" data-pl-filter="${key}" data-pl-value="${val}">${en}${zh ? ` <span class="pl-zh">${zh}</span>` : ''}</button>`;
    const card = (en, zh, v, cls = '') => `<div class="pl-stat"><div class="pl-stat-k">${en} <span class="pl-zh">${zh}</span></div><div class="pl-stat-v${cls ? ' ' + cls : ''}">${v}</div></div>`;
    const sel = (key, label, opts) => `<label class="pl-select"><span>${label}</span><select data-pl-select="${key}"><option value="all">全部</option>${opts}</select></label>`;
    const list = rows.slice().sort((a, b) => (b.entry_time || 0) - (a.entry_time || 0));
    const page = list.slice(0, shownLimit);
    const openRows = (detailsEnabled ? rows : (data.rows || [])).filter(r => r.status === 'open').sort((a, b) => (b.entry_time || 0) - (a.entry_time || 0));
    const nForward = forward.length, nReplay = replay.length;
    const side = r => `<span class="lm-tag ${r.direction === 'long' ? 'lm-long' : 'lm-short'}">${r.direction === 'long' ? '多' : '空'}</span>`;
    const chartLink = id => id ? `<button type="button" class="pl-link" data-pl-open="${esc(id)}" title="打开这笔的复盘图">看图</button>` : '';
    const chartRows = [];
    const rowChart = r => { const i = chartRows.push(r) - 1; return (r.card_id || r.signal_id || (r.symbol && r.timeframe)) ? `<button type="button" class="pl-link" data-pl-row="${i}" title="打开复盘卡或定位行情图">看图</button>` : ''; };
    const tradeRow = r => {
      const rv = rOf(r), pv = pctOf(r);
      const legTag = reached2R(r) ? '<span class="lm-tag lm-long" title="峰值到过 +2R（半仓锁利、提保本）">🛡️+2R</span> ' : '';
      return `<tr><td>${esc(r.entry_dt)}</td><td>${esc(String(r.name || '').replace('加权指数', ''))}</td><td>${esc(r.pair)}</td>
        <td><span class="mr-zh">${esc(r.sub_branch || 'L0_Base')}</span></td><td>${side(r)}</td>
        <td class="${rv >= 0 ? 'up' : 'down'}">${r.status === 'open' ? 'open ' : ''}${fmtR(rv)}</td>
        <td class="${pv >= 0 ? 'up' : 'down'}">${fmtPct(pv)}</td>
        <td>${r.best_fav_r != null ? fmtR(r.best_fav_r) : '—'}</td>
        <td>${legTag}${esc(exitName(r.exit_reason)[1] || exitName(r.exit_reason)[0])}</td><td>${r.bars_held ?? ''}</td><td>${rowChart(r)}</td></tr>`;
    };
    const tradeHead = '<thead><tr><th>Entry 入场</th><th>Symbol 品种</th><th>Pair 周期对</th><th>Branch 子分支</th><th>Side 方向</th><th>R</th><th>% 收益率</th><th>MFE 峰值</th><th>Exit 离场</th><th>Held 根数</th><th></th></tr></thead>';
    // Forward shadow strategies + D-65 standalone leaderboard merged into one linked overview table; Cap-7 portfolios collapsible.
    const fwd = sh?.scopes ? (Object.entries(sh.scopes).find(([k]) => k.startsWith('forward')) || [])[1] : null;
    const fmtOptR = v => (v == null || !Number.isFinite(Number(v))) ? '—' : fmtR(v);
    const fmtOptPct = (v, digits = 2) => (v == null || !Number.isFinite(Number(v))) ? '—' : `${Number(v) >= 0 ? '+' : ''}${Number(v).toFixed(digits)}%`;
    const portFwd = sh?.portfolios ? (Object.entries(sh.portfolios).find(([k]) => k.startsWith('forward')) || [])[1] : null;
    const portRol = sh?.portfolios ? (Object.entries(sh.portfolios).find(([k]) => k.startsWith('rolling')) || [])[1] : null;
    const portRolMap = new Map((portRol || []).map(p => [p.name, p]));
    const lbList = Array.isArray(sh?.standalone_leaderboard) ? sh.standalone_leaderboard : [];
    const lbMap = new Map(lbList.map(r => [r.name, r]));
    const fwdMap = new Map((fwd || []).map(x => [x.name, x]));
    const mergedNames = [...new Set([...(lbList.map(r => r.name)), ...((fwd || []).map(x => x.name))])];
    const mergedShadowRows = sortedShadowRows(mergedNames.map(name => {
      const f = fwdMap.get(name) || {};
      const lb = lbMap.get(name) || {};
      return {
        name,
        desc: lb.desc || '',
        closed_count: f.closed_count ?? lb.fwd_x0_closed,
        open_count: f.open_count ?? lb.fwd_open,
        progress_to_100_pct: f.progress_to_100_pct,
        win_rate_net2t_pct: f.win_rate_net2t_pct,
        gross_sum_r: f.gross_sum_r,
        net2t_sum_r: f.net2t_sum_r ?? lb.fwd_x0_net2t_sum_r,
        net2t_sum_pct: f.net2t_sum_pct,
        net2t_avg_r: f.net2t_avg_r,
        xch3_closed_count: f.xch3_closed_count ?? lb.fwd_xch3_closed,
        xch3_net2t_sum_r: f.xch3_net2t_sum_r ?? lb.fwd_xch3_net2t_sum_r,
        roll_xch3_closed: lb.roll_xch3_closed,
        roll_xch3_net2t_sum_r: lb.roll_xch3_net2t_sum_r,
        span_years: lb.span_years,
        hist_n: lb.hist_n,
        ann_d57_pct: lb.ann_d57_pct,
        ann_2t_pct: lb.ann_2t_pct,
        max_dd_pct: lb.max_dd_pct,
        win_rate_pct: lb.win_rate_pct,
        payoff_ratio: lb.payoff_ratio,
        open: f.open || [],
      };
    }));
    const cap7Main = (portFwd || []).find(x => x.name === 'PORT_Core3_XCH3_Cap7');

    // Main Run48 ledger summary row so users can also click back to Run48 主模型 in the same overview table.
    const mainFwdRows = scopeRows(data.rows || [], 'forward', since);
    const mainFwdStats = stats(mainFwdRows, 'gross');
    const mainFwdNet1Stats = stats(mainFwdRows, 'net');
    const mainClosedPcts = mainFwdRows.filter(r => r.status === 'closed').map(r => pctOf(r, 'net'));
    const mainNetPct = Array.isArray(data.rows) && mainClosedPcts.every(Number.isFinite) ? mainClosedPcts.reduce((a, v) => a + v, 0) : null;
    const mainOpenCount = (data.rows || []).filter(r => r.status === 'open').length;
    const mainLb = lbMap.get('Run48_Base') || {};
    const mainRowHtml = `<tr class="pl-strategy-row ${selectedStrategy === '__main__' ? 'active' : ''}">
      <td>${available ? `<button type="button" class="pl-link pl-strat-btn" data-pl-strategy="__main__">${selectedStrategy === '__main__' ? '▶ ' : ''}<b>Run48 主模型（原账本）</b></button>` : '<b>Run48 主模型（原账本）</b>'}</td>
      <td>${esc(mainLb.desc || `run ${mv.run || '48'} · ${mv.entry_mode || ''} · ${mv.exit_mode || ''}`)}</td>
      <td>${mainFwdStats.n} / ${mainOpenCount}</td>
      <td>${mainFwdStats.n ? (mainFwdStats.win * 100).toFixed(1) + '%' : '—'}</td>
      <td class="${mainFwdStats.sum >= 0 ? 'up' : 'down'}">${fmtR(mainFwdStats.sum)}</td>
      <td class="${mainFwdNet1Stats.sum >= 0 ? 'up' : 'down'}">${fmtR(mainFwdNet1Stats.sum)} <span class="pl-zh">(1t 均 ${fmtR(mainFwdNet1Stats.avg)})</span></td>
      <td class="${mainNetPct == null ? '' : mainNetPct >= 0 ? 'up' : 'down'}" title="原账本口径，进出各1跳；沿用净R列的1t标记">${fmtOptPct(mainNetPct)} <span class="pl-zh">(1t)</span></td>
      <td>—</td>
      <td>—</td>
      <td class="${Number(mainLb.ann_d57_pct) >= 0 ? 'up' : 'down'}">${mainLb.ann_d57_pct != null ? `<b>${fmtOptPct(mainLb.ann_d57_pct)}</b> (${fmtOptPct(mainLb.ann_2t_pct)})` : '—'}${mainLb.hist_n != null ? ` · ${mainLb.hist_n}` : ''}</td>
      <td>${mainLb.max_dd_pct != null ? Number(mainLb.max_dd_pct).toFixed(1) + '%' : '—'}${mainLb.win_rate_pct != null ? ` · ${Number(mainLb.win_rate_pct).toFixed(1)}% / ${Number(mainLb.payoff_ratio ?? 0).toFixed(2)}` : ''}</td>
    </tr>`;

    const portBlock = !(portFwd && portFwd.length) ? '' : `<details class="pl-group pl-shadow pl-portfolios" open>
      <summary class="pl-group-title">Shadow portfolios (Cap-7) <span class="pl-zh">分仓封顶组合影子账本（点击展开/收起 · D-56：Run48 + P-G120 + P-H05 × 封顶 ≤7 笔未保本）</span></summary>
      <table class="lm-pos-table"><thead><tr><th>组合账本</th><th>角色 / 离场</th><th>前向 已平 / 在途(未保本)</th><th>前向 峰值 / 跳过</th><th>前向 扣1t SumR</th><th>前向 扣2t SumR (均R)</th><th>近 900 根 已平 / 峰值 / 跳过</th><th>近 900 根 扣2t SumR</th></tr></thead><tbody>
      ${portFwd.map(p => {
        const rr = portRolMap.get(p.name) || {};
        return `<tr><td><b>${esc(p.name)}</b></td><td>${esc(p.role || '')} · <code>${esc(p.exit_scheme || '')}</code></td>
          <td>${p.closed_count ?? 0} / ${p.open_count ?? 0} (${p.open_unbreakeven_count ?? 0})</td>
          <td>${p.peak_unbreakeven_positions ?? 0} / ${p.skipped_by_cap_count ?? 0}</td>
          <td class="${Number(p.net1t_sum_r) >= 0 ? 'up' : 'down'}">${fmtOptR(p.net1t_sum_r)}</td>
          <td class="${Number(p.net2t_sum_r) >= 0 ? 'up' : 'down'}"><b>${fmtOptR(p.net2t_sum_r)}</b> (${fmtOptR(p.net2t_avg_r)})</td>
          <td>${rr.closed_count ?? '—'} / ${rr.peak_unbreakeven_positions ?? '—'} / ${rr.skipped_by_cap_count ?? '—'}</td>
          <td class="${Number(rr.net2t_sum_r) >= 0 ? 'up' : 'down'}">${fmtOptR(rr.net2t_sum_r)}</td></tr>`;
      }).join('')}
      </tbody></table>
      ${(cap7Main?.open || []).length ? `<div class="pl-shadow-open">主组合在途 (${esc(cap7Main.name)})：${cap7Main.open.map(o => `<span class="pl-chip">${o.strategy_source ? `${esc(o.strategy_source)} · ` : ''}${esc(String(o.name || o.symbol || '').replace('加权指数', ''))} ${esc(o.micro_tf || '')} ${o.direction === 'long' ? '多' : '空'} · ${esc(String(o.entry_time || '').slice(5, 16).replace('T', ' '))}${chartLink(o.signal_id)}</span>`).join('')}</div>` : ''}
      </details>`;

    const overviewBlock = !mergedShadowRows.length && !(data.rows || []).length ? '' : `<div class="pl-group pl-shadow pl-overview">
      <div class="pl-group-title">Standalone strategy leaderboard & Forward shadow <span class="pl-zh">独立策略总览与年化回撤总榜（${esc(sh?.forward_freeze_date || since)} 起 · 点击任意策略行联动下方曲线与明细）</span></div>
      <table class="lm-pos-table pl-overview-table"><thead><tr><th>策略</th><th>定位说明</th><th>前向 已平 / 持仓 (进度)</th><th>胜率 (2t)</th><th>合计 毛R</th><th aria-sort="${sortAria('net2t_sum_r')}"><button type="button" class="pl-link" data-pl-sort="net2t_sum_r" title="点击切换：升序、降序、默认顺序">合计 净R（扣2跳）${sortLabel('net2t_sum_r')}</button></th><th aria-sort="${sortAria('net2t_sum_pct')}"><button type="button" class="pl-link" data-pl-sort="net2t_sum_pct" title="独立策略使用与明细相同的主离场账本（X-CH3 等），逐笔扣2跳收益率相加；缺少该账本时取基础账本。原账本首行另按扣1跳计算；点击切换排序">主离场净收益率 %（扣2跳）${sortLabel('net2t_sum_pct')}</button></th><th>严格因果 X-CH3 净R（已平）</th><th>近 900 根 X-CH3</th><th>D-57 年化 (2t 年化) / 历史N</th><th>历史回撤 / 胜率·盈亏比</th></tr></thead><tbody>
      ${mainRowHtml}
      ${mergedShadowRows.map(x => `<tr class="pl-strategy-row ${selectedStrategy === x.name ? 'active' : ''}">
        <td>${available ? `<button type="button" class="pl-link pl-strat-btn" data-pl-strategy="${esc(x.name)}">${selectedStrategy === x.name ? '▶ ' : ''}<b>${esc(x.name)}</b></button>` : `<b>${esc(x.name)}</b>`}</td>
        <td class="pl-desc-cell">${esc(x.desc || '—')}</td>
        <td>${x.closed_count ?? '—'} / ${x.open_count ?? '—'}${x.progress_to_100_pct != null ? ` <span class="pl-zh">(${Number(x.progress_to_100_pct).toFixed(0)}%)</span>` : ''}</td>
        <td>${x.win_rate_net2t_pct != null ? Number(x.win_rate_net2t_pct).toFixed(1) + '%' : '—'}</td>
        <td class="${Number(x.gross_sum_r) >= 0 ? 'up' : 'down'}">${fmtOptR(x.gross_sum_r)}</td>
        <td class="${Number(x.net2t_sum_r) >= 0 ? 'up' : 'down'}"><b>${fmtOptR(x.net2t_sum_r)}</b>${x.net2t_avg_r != null ? ` <span class="pl-zh">(${fmtR(x.net2t_avg_r)})</span>` : ''}</td>
        <td class="${x.net2t_sum_pct == null || x.net2t_sum_pct === '' || !Number.isFinite(Number(x.net2t_sum_pct)) ? '' : Number(x.net2t_sum_pct) >= 0 ? 'up' : 'down'}">${fmtOptPct(x.net2t_sum_pct)}</td>
        <td class="${Number(x.xch3_net2t_sum_r) >= 0 ? 'up' : 'down'}">${x.xch3_net2t_sum_r != null ? `<b>${fmtR(x.xch3_net2t_sum_r)}</b> (${x.xch3_closed_count ?? 0})` : '—'}</td>
        <td class="${Number(x.roll_xch3_net2t_sum_r) >= 0 ? 'up' : 'down'}">${x.roll_xch3_net2t_sum_r != null ? `${fmtOptR(x.roll_xch3_net2t_sum_r)} (${x.roll_xch3_closed ?? 0})` : '—'}</td>
        <td class="${Number(x.ann_d57_pct) >= 0 ? 'up' : 'down'}">${x.ann_d57_pct != null ? `<b>${fmtOptPct(x.ann_d57_pct)}</b> (${fmtOptPct(x.ann_2t_pct)})` : '—'}${x.hist_n != null ? ` <span class="pl-zh">· ${x.hist_n}</span>` : ''}</td>
        <td>${x.max_dd_pct != null ? Number(x.max_dd_pct).toFixed(1) + '%' : '—'}${x.win_rate_pct != null ? ` · ${Number(x.win_rate_pct).toFixed(1)}% / ${Number(x.payoff_ratio ?? 0).toFixed(2)}` : ''}</td>
      </tr>`).join('')}
      </tbody></table>
      ${(fwd || []).some(x => (x.open || []).length) ? `<details class="pl-shadow-open-details"><summary>影子在途持仓（${(fwd || []).reduce((n, x) => n + (x.open || []).length, 0)}）</summary><div class="pl-shadow-open">${(fwd || []).flatMap(x => (x.open || []).map(o => `<span class="pl-chip">${esc(x.name)} · ${esc(String(o.name || o.symbol || '').replace('加权指数', ''))} ${esc(o.micro_tf || '')} ${o.direction === 'long' ? '多' : '空'} · ${esc(String(o.entry_time || '').slice(5, 16).replace('T', ' '))}${chartLink(o.signal_id)}</span>`)).join('')}</div></details>` : ''}
      ${sh ? `<div class="pl-zh">更新 ${esc(String(sh.updated_at || '').slice(0, 16).replace('T', ' '))} · ${esc(sh.decision_ref || '')}</div>` : ''}
      </div>`;

    const selectedLabel = selectedStrategy === '__main__' ? 'Run48 主模型（原账本）' : selectedStrategy;
    const selectedDesc = selectedStrategy === '__main__'
      ? `run ${esc(mv.run)} · ${esc(mv.entry_mode)} + ${esc(mv.sideways_filter)} + ${esc(mv.exit_mode)} + ${esc(mv.position_mode)}`
      : esc(lbMap.get(selectedStrategy)?.desc || `${selectedStrategy} 独立账本`);

    const incData = data?.incubator || root.IncubatorSignalsUI?.state?.data || null;
    const incSection = renderIncubatorSection(incData);

    container.innerHTML = `
      ${overviewBlock}
      <section class="pl-detail-panel" aria-label="当前选中策略联动统计与曲线">
        <div class="pl-detail-head">
          <div class="pl-group-title">📊 当前选中策略明细：<select aria-label="选择策略账本" data-pl-strategy-select><option value="__main__" ${selectedStrategy === '__main__' ? 'selected' : ''}>Run48 主模型（原账本）</option>${(available ? strategyNames : []).map(name => `<option value="${esc(name)}" ${name === selectedStrategy ? 'selected' : ''}>${esc(name)}</option>`).join('')}</select></div>
          <div class="pl-zh">${selectedDesc} · 数据更新 ${esc(String(data.updated_at || '').slice(0, 16).replace('T', ' '))}${available ? '' : ' · 策略明细需重启研究台服务后刷新'}${detail?.loading ? ' · 正在读取明细…' : detail?.error ? ' · 明细读取失败：' + esc(detail.error) : ''}</div>
        </div>
        <div ${detail?.loading || detail?.error ? 'hidden' : ''}>
          <div class="pl-filters pl-scope">
            ${seg('scope', 'forward', 'Forward', '前向（' + since + ' 起，' + nForward + ' 笔）')}${seg('scope', 'replay', 'Replay', (detail?.replay_rolling ? '滚动历史（前向起点前，' : '历史回放（') + nReplay + ' 笔）')}${seg('scope', 'all', 'All', detailsEnabled ? '前向 + 滚动历史' : '全部')}
            <span class="pl-scope-note">${filters.scope === 'forward' ? '当前以下曲线、统计及明细仅作用于「' + esc(selectedLabel) + '」的前向区间' : filters.scope === 'replay' ? '滚动历史只作参考，不当前向成绩；仅作用于「' + esc(selectedLabel) + '」' : '当前统计「' + esc(selectedLabel) + '」全部区间'}</span>
          </div>
          <div class="pl-filters">
            ${seg('window', 'all', 'All', '')}${seg('window', '7d', '7d', '近7天')}${seg('window', '30d', '30d', '近1月')}${seg('window', '90d', '90d', '近3月')}${seg('window', '180d', '180d', '近半年')}
            <input type="date" class="lm-date-input" data-pl-date="from" value="${esc(filters.from)}" title="起始日期 From">
            <input type="date" class="lm-date-input" data-pl-date="to" value="${esc(filters.to)}" title="截止日期 To">
            <span class="pl-sep"></span>${seg('account', 'all', 'Per-Pair', '单周期独立')}${seg('account', 'unified', 'Unified', '同品种跨周期去重')}
            <span class="pl-sep"></span>${seg('basis', 'gross', 'Gross', '毛R')}${seg('basis', 'net', 'Net 1t', '扣1跳净R')}${detailsEnabled ? seg('basis', 'net2', 'Net 2t', '扣2跳净R') : ''}
          </div>
          <div class="pl-filters">
            ${seg('dir', 'all', 'All', '')}${seg('dir', 'long', 'Long', '多')}${seg('dir', 'short', 'Short', '空')}
            <span class="pl-sep"></span>${seg('status', 'all', 'All', '')}${seg('status', 'open', 'Open', '持仓中')}${seg('status', 'closed', 'Closed', '已平仓')}
            ${sel('branch', '子分支', branches.map(b => `<option value="${esc(b)}" ${filters.branch === b ? 'selected' : ''}>${esc(branchName(b))}</option>`).join(''))}
            ${sel('pair', '周期对', pairs.map(p => `<option value="${esc(p)}" ${filters.pair === p ? 'selected' : ''}>${esc(p)}</option>`).join(''))}
            ${sel('symbol', '品种', symbols.map(p => `<option value="${esc(p)}" ${filters.symbol === p ? 'selected' : ''}>${esc(shortSymbol(p))}</option>`).join(''))}
          </div>
          <div class="pl-stats">
            ${card('Trades', '笔数', rows.length)}${card('Open', '持仓中', rows.filter(r => r.status === 'open').length)}${card('Closed', '已平仓', s.n)}
            ${card('Win rate', '胜率', (s.win * 100).toFixed(1) + '%')}${card('Avg R', '平均', fmtR(s.avg), s.avg >= 0 ? 'up' : 'down')}${card('Sum R', '合计', fmtR(s.sum), s.sum >= 0 ? 'up' : 'down')}${card('Max DD', '最大回撤', fmtR(-eq.maxDD))}
            ${card('Avg %', '平均收益率', fmtPct(s.avgPct))}${card('Sum %', '合计收益率', fmtPct(s.sumPct))}${card('Max DD %', '回撤%', fmtPct(-eqPct.maxDD))}
          </div>
          <div class="pl-equity-section">
            <div class="pl-group-title">Equity, closed trades by exit time <span class="pl-zh">累计曲线（${esc(selectedLabel)} · 按平仓时间）</span>
              ${seg('curve', 'pct', '%', '收益率')}${seg('curve', 'r', 'R', 'R')}
              <span class="pl-help" title="收益率 = 每笔标的价格涨跌幅（R × 初始止损距离 ÷ 入场价），不含杠杆、每笔等额本金、单利相加；不是账户收益率。Return % = the underlying's move per trade, no leverage, same capital per trade, summed — not an account return.">? 收益率怎么算</span></div>
            ${filters.curve === 'r' ? equitySvg(eq.points) : equitySvg(eqPct.points, fmtPct)}
          </div>
          ${openRows.length ? `<div class="pl-group pl-open"><div class="pl-group-title">Open positions <span class="pl-zh">当前持仓（${openRows.length}）</span></div><table class="lm-pos-table">${tradeHead}<tbody>${openRows.map(tradeRow).join('')}</tbody></table></div>` : ''}
          <details class="pl-group pl-breakdown-details" open>
            <summary class="pl-group-title">多维归因统计 <span class="pl-zh">按子分支 / 方向 / 周期对 / 小周期 / 品种 / 离场原因</span></summary>
            <div class="pl-groups">
              ${groupTable('By sub-branch', '按入场子分支', groupStats(rows, r => branchName(r.sub_branch)))}
              ${groupTable('By direction', '按方向', groupStats(rows, r => r.direction === 'long' ? 'Long 多' : 'Short 空'))}
              ${groupTable('By TF pair', '按周期对', groupStats(rows, r => r.pair))}
              ${groupTable('By micro TF', '按小周期', groupStats(rows, r => r.timeframe))}
              ${groupTable('By symbol', '按品种', groupStats(rows, r => shortSymbol(r.symbol)))}
              ${groupTable('By exit', '按离场原因', groupStats(rows, r => exitName(r.exit_reason)[1] || exitName(r.exit_reason)[0]))}
            </div>
          </details>
          <div class="pl-group">
            <div class="pl-group-title">Trades 明细（${esc(selectedLabel)} · 显示 ${page.length} / ${list.length}，最新在上）</div>
            <table class="lm-pos-table pl-trades">${tradeHead}<tbody>${page.map(tradeRow).join('')}</tbody></table>
            ${list.length > page.length ? `<button type="button" class="secondary-btn pl-more" data-pl-more="1">再显示 ${Math.min(PAGE, list.length - page.length)} 笔（还有 ${list.length - page.length} 笔）</button>` : ''}
          </div>
        </div>
      </section>
      ${portBlock}
      ${incSection.html}`;
    container.onclick = e => {
      const strategy = e.target.closest('[data-pl-strategy]');
      if (strategy && available) { selectStrategy(strategy.dataset.plStrategy); handlers.onSelectStrategy?.(selectedStrategy); render(container, data, handlers); return; }
      const sort = e.target.closest('[data-pl-sort]');
      if (sort && ['net2t_sum_r', 'net2t_sum_pct'].includes(sort.dataset.plSort)) { advanceShadowSort(sort.dataset.plSort); render(container, data, handlers); return; }
      const f = e.target.closest('[data-pl-filter]');
      if (f) { filters[f.dataset.plFilter] = f.dataset.plValue; shownLimit = PAGE; render(container, data, handlers); return; }
      if (e.target.closest('[data-pl-more]')) { shownLimit += PAGE; render(container, data, handlers); return; }
      const incBtn = e.target.closest('[data-pl-inc-idx]');
      if (incBtn && typeof handlers.onOpen === 'function') {
        const sig = incSection.recent[Number(incBtn.dataset.plIncIdx)];
        if (sig) handlers.onOpen(sig.id, { symbol: sig.symbol, timeframe: sig.micro_tf, signal_time: sig.signal_time });
        return;
      }
      const rowLink = e.target.closest('[data-pl-row]');
      if (rowLink && typeof handlers.onOpen === 'function') { const row = chartRows[Number(rowLink.dataset.plRow)]; if (row) handlers.onOpen(row.card_id || row.signal_id, row); return; }
      const o = e.target.closest('[data-pl-open]');
      if (o && typeof handlers.onOpen === 'function') handlers.onOpen(o.dataset.plOpen);
    };
    container.onchange = e => {
      const strategy = e.target.closest('[data-pl-strategy-select]');
      if (strategy && available) { selectStrategy(strategy.value); handlers.onSelectStrategy?.(selectedStrategy); render(container, data, handlers); return; }
      const sel = e.target.closest('[data-pl-select]');
      if (sel) { filters[sel.dataset.plSelect] = sel.value; shownLimit = PAGE; render(container, data, handlers); return; }
      const dt = e.target.closest('[data-pl-date]');
      if (dt) { filters[dt.dataset.plDate] = dt.value || ''; shownLimit = PAGE; render(container, data, handlers); }
    };
  }

  root.PaperLedgerUI = { filterRows, scopeRows, reached2R, stats, groupStats, equity, pctOf, render, renderIncubatorSection, filters, selectStrategy, EXIT_NAMES, SUB_BRANCH_NAMES };
  if (typeof module !== 'undefined' && module.exports) module.exports = root.PaperLedgerUI;
})(typeof window === 'undefined' ? globalThis : window);
