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
  const filters = {
    dir: 'all', status: 'all', pair: 'all', symbol: 'all',
    branch: 'all', window: 'all', from: '', to: '',
    account: 'all', basis: 'gross', curve: 'pct',
  };
  const esc = v => String(v ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const fmtR = r => (r == null || !Number.isFinite(Number(r))) ? '—' : `${r >= 0 ? '+' : ''}${Number(r).toFixed(2)}R`;
  const exitName = reason => EXIT_NAMES[reason] || [reason || '—', reason || '—'];
  const branchName = b => SUB_BRANCH_NAMES[b] || (b || 'L0_Base');
  const shortSymbol = s => String(s || '').replace('KQ.i@', '');
  const rOf = (r, basis = filters.basis) => (basis === 'net' && r?.net_ret_r != null) ? Number(r.net_ret_r) : Number(r?.ret_r);
  const fmtPct = v => (v == null || !Number.isFinite(Number(v))) ? '—' : `${v >= 0 ? '+' : ''}${Number(v).toFixed(2)}%`;
  // Return % of one trade: R x initial risk / entry price (the underlying's move; no leverage, same capital per trade).
  // Without a stop price, fall back to the plain price move (gross only).
  function pctOf(r, basis = filters.basis) {
    const entry = Number(r?.entry_price), sl = Number(r?.sl_price), rv = rOf(r, basis);
    if (!(entry > 0)) return NaN;
    if (Number.isFinite(sl) && sl !== entry && Number.isFinite(rv)) return rv * Math.abs(entry - sl) / entry * 100;
    const px = Number(r?.status === 'closed' ? r?.exit_price : (r?.last_price ?? r?.exit_price));
    return Number.isFinite(px) ? (r?.direction === 'short' ? -1 : 1) * (px - entry) / entry * 100 : NaN;
  }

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
    if (!points.length) return '<div class="empty-copy">暂无已平仓交易</div>';
    const W = 900, H = 160, vals = points.map(p => p.v), mn = Math.min(0, ...vals), mx = Math.max(0, ...vals);
    const y = v => 8 + (mx - v) / ((mx - mn) || 1) * (H - 24), x = i => 8 + i * (W - 16) / Math.max(1, points.length - 1);
    const path = points.map((p, i) => (i ? 'L' : 'M') + x(i).toFixed(1) + ',' + y(p.v).toFixed(1)).join('');
    const last = points[points.length - 1].v;
    return `<svg class="pl-equity" viewBox="0 0 ${W} ${H}" role="img" aria-label="Equity in R">
      <line x1="0" x2="${W}" y1="${y(0)}" y2="${y(0)}" stroke="#cbd5e1" stroke-dasharray="3 3"/>
      <path d="${path}" fill="none" stroke="#2d6cdf" stroke-width="2"/>
      <text x="${W - 6}" y="${y(last) - 6}" text-anchor="end" font-size="11" fill="#2d6cdf">${fmt(last)}</text></svg>`;
  }

  function groupTable(title, zh, groups) {
    return `<div class="pl-group"><div class="pl-group-title">${title} <span class="pl-zh">${zh}</span></div>
      <table class="lm-pos-table"><thead><tr><th></th><th>n</th><th>Win 胜率</th><th>Avg 平均</th><th title="平均收益率">Avg % 平均%</th><th>Sum 合计</th><th title="合计收益率">Sum % 合计%</th></tr></thead><tbody>
      ${groups.map(([k, s]) => `<tr><td>${esc(k)}</td><td>${s.n}</td><td>${(s.win * 100).toFixed(0)}%</td>
        <td class="${s.avg >= 0 ? 'up' : 'down'}">${fmtR(s.avg)}</td><td class="${s.avgPct >= 0 ? 'up' : 'down'}">${fmtPct(s.avgPct)}</td>
        <td class="${s.sum >= 0 ? 'up' : 'down'}">${fmtR(s.sum)}</td><td class="${s.sumPct >= 0 ? 'up' : 'down'}">${fmtPct(s.sumPct)}</td></tr>`).join('')}
      </tbody></table></div>`;
  }

  function render(container, data, handlers = {}) {
    if (!container) return;
    if (!data) { container.innerHTML = '<div class="empty-copy">正在读取虚拟持仓…</div>'; return; }
    const all = data.rows || [], rows = filterRows(all), s = stats(rows), eq = equity(rows), eqPct = equity(rows, filters.basis, 'pct');
    const pairs = [...new Set(all.map(r => r.pair))].sort(), symbols = [...new Set(all.map(r => r.symbol))].sort();
    const branches = [...new Set(all.map(r => r.sub_branch || 'L0_Base'))].sort();
    const mv = data.model_version || {};
    const seg = (key, val, en, zh) => `<button type="button" class="lm-subtab-btn ${filters[key] === val ? 'active' : ''}" data-pl-filter="${key}" data-pl-value="${val}">${en} <span class="pl-zh">${zh}</span></button>`;
    const card = (en, zh, v) => `<div class="pl-stat"><div class="pl-stat-k">${en} <span class="pl-zh">${zh}</span></div><div class="pl-stat-v">${v}</div></div>`;
    const list = rows.slice().sort((a, b) => (b.entry_time || 0) - (a.entry_time || 0));
    container.innerHTML = `
      <div class="pl-head">Model 模型: run ${esc(mv.run)} · ${esc(mv.entry_mode)} + ${esc(mv.sideways_filter)} + ${esc(mv.exit_mode)} + ${esc(mv.position_mode)} ·
        updated 更新 ${esc(String(data.updated_at || '').slice(0, 16).replace('T', ' '))} · <span class="pl-zh">R 直接用账本数字</span></div>
      <div class="pl-filters">
        ${seg('window', 'all', 'All', '全部')}${seg('window', '7d', '7d', '近7天')}${seg('window', '30d', '30d', '近1月')}${seg('window', '90d', '90d', '近3月')}${seg('window', '180d', '180d', '近半年')}
        <input type="date" class="lm-date-input" data-pl-date="from" value="${esc(filters.from)}" title="起始日期 From">
        <input type="date" class="lm-date-input" data-pl-date="to" value="${esc(filters.to)}" title="截止日期 To">
        <span class="pl-sep"></span>${seg('account', 'all', 'Per-Pair', '单周期独立')}${seg('account', 'unified', 'Unified', '同品种跨周期去重')}
        <span class="pl-sep"></span>${seg('basis', 'gross', 'Gross', '毛R')}${seg('basis', 'net', 'Net 1t', '扣1跳净R')}
      </div>
      <div class="pl-filters">
        ${seg('dir', 'all', 'All', '全部')}${seg('dir', 'long', 'Long', '多')}${seg('dir', 'short', 'Short', '空')}
        <span class="pl-sep"></span>${seg('status', 'all', 'All', '全部')}${seg('status', 'open', 'Open', '持仓中')}${seg('status', 'closed', 'Closed', '已平仓')}
        <select data-pl-select="branch"><option value="all">All branches 全部子分支</option>${branches.map(b => `<option value="${esc(b)}" ${filters.branch === b ? 'selected' : ''}>${esc(branchName(b))}</option>`).join('')}</select>
        <select data-pl-select="pair"><option value="all">All TF pairs 全部周期对</option>${pairs.map(p => `<option value="${esc(p)}" ${filters.pair === p ? 'selected' : ''}>${esc(p)}</option>`).join('')}</select>
        <select data-pl-select="symbol"><option value="all">All symbols 全部品种</option>${symbols.map(p => `<option value="${esc(p)}" ${filters.symbol === p ? 'selected' : ''}>${esc(shortSymbol(p))}</option>`).join('')}</select>
      </div>
      <div class="pl-stats">
        ${card('Trades', '笔数', rows.length)}${card('Open', '持仓中', rows.filter(r => r.status === 'open').length)}${card('Closed', '已平仓', s.n)}
        ${card('Win rate', '胜率', (s.win * 100).toFixed(1) + '%')}${card('Avg R', '平均', fmtR(s.avg))}${card('Sum R', '合计', fmtR(s.sum))}${card('Max drawdown', '最大回撤', fmtR(-eq.maxDD))}
      </div>
      <div class="pl-stats">
        ${card('Avg return', '平均收益率', fmtPct(s.avgPct))}${card('Sum return', '合计收益率', fmtPct(s.sumPct))}${card('Max drawdown %', '最大回撤', fmtPct(-eqPct.maxDD))}
        <div class="pl-pct-note">收益率 = 每笔标的价格涨跌幅（R × 初始止损距离 ÷ 入场价），<b>不含杠杆</b>、每笔等额本金、单利相加；不是账户收益率。<span class="pl-zh">Return % = the underlying's move per trade, no leverage, same capital per trade, summed — not an account return.</span></div>
      </div>
      <div class="pl-group-title">Equity, closed trades by exit time <span class="pl-zh">累计曲线（按平仓时间）</span>
        ${seg('curve', 'pct', '%', '收益率')}${seg('curve', 'r', 'R', 'R')}</div>
      ${filters.curve === 'r' ? equitySvg(eq.points) : equitySvg(eqPct.points, fmtPct)}
      <div class="pl-groups">
        ${groupTable('By sub-branch', '按入场子分支', groupStats(rows, r => branchName(r.sub_branch)))}
        ${groupTable('By direction', '按方向', groupStats(rows, r => r.direction === 'long' ? 'Long 多' : 'Short 空'))}
        ${groupTable('By TF pair', '按周期对', groupStats(rows, r => r.pair))}
        ${groupTable('By micro TF', '按小周期', groupStats(rows, r => r.timeframe))}
        ${groupTable('By symbol', '按品种', groupStats(rows, r => shortSymbol(r.symbol)))}
        ${groupTable('By exit', '按离场原因', groupStats(rows, r => exitName(r.exit_reason)[1] || exitName(r.exit_reason)[0]))}
      </div>
      <div class="pl-group-title">Trades 明细 (${list.length})</div>
      <table class="lm-pos-table"><thead><tr><th>Entry 入场</th><th>Symbol 品种</th><th>Pair 周期对</th><th>Branch 子分支</th><th>Side 方向</th><th>R</th><th>% 收益率</th><th>MFE 峰值</th><th>Exit 离场</th><th>Held 根数</th><th></th></tr></thead><tbody>
      ${list.map(r => {
        const rv = rOf(r), pv = pctOf(r);
        const legTag = r.leg1_closed || r.breakeven_armed ? '<span class="lm-tag lm-long" title="已触及+2R半仓锁利并提保本">🛡️+2R锁</span> ' : '';
        return `<tr><td>${esc(r.entry_dt)}</td><td>${esc(String(r.name || '').replace('加权指数', ''))}</td><td>${esc(r.pair)}</td>
        <td><span class="mr-zh">${esc(r.sub_branch || 'L0_Base')}</span></td>
        <td><span class="lm-tag ${r.direction === 'long' ? 'lm-long' : 'lm-short'}">${r.direction === 'long' ? '多' : '空'}</span></td>
        <td class="${rv >= 0 ? 'up' : 'down'}">${r.status === 'open' ? 'open ' : ''}${fmtR(rv)}</td>
        <td class="${pv >= 0 ? 'up' : 'down'}">${fmtPct(pv)}</td>
        <td>${r.best_fav_r != null ? fmtR(r.best_fav_r) : '—'}</td>
        <td>${legTag}${esc(exitName(r.exit_reason)[1] || exitName(r.exit_reason)[0])}</td><td>${r.bars_held ?? ''}</td>
        <td>${r.signal_id ? `<button type="button" class="secondary-btn lm-btn-sm" data-pl-open="${esc(r.signal_id)}">看图 →</button>` : ''}</td></tr>`;
      }).join('')}
      </tbody></table>`;
    container.onclick = e => {
      const f = e.target.closest('[data-pl-filter]');
      if (f) { filters[f.dataset.plFilter] = f.dataset.plValue; render(container, data, handlers); return; }
      const o = e.target.closest('[data-pl-open]');
      if (o && typeof handlers.onOpen === 'function') handlers.onOpen(o.dataset.plOpen);
    };
    container.onchange = e => {
      const sel = e.target.closest('[data-pl-select]');
      if (sel) { filters[sel.dataset.plSelect] = sel.value; render(container, data, handlers); return; }
      const dt = e.target.closest('[data-pl-date]');
      if (dt) { filters[dt.dataset.plDate] = dt.value || ''; render(container, data, handlers); }
    };
  }

  root.PaperLedgerUI = { filterRows, stats, groupStats, equity, pctOf, render, filters, EXIT_NAMES, SUB_BRANCH_NAMES };
  if (typeof module !== 'undefined' && module.exports) module.exports = root.PaperLedgerUI;
})(typeof window === 'undefined' ? globalThis : window);
