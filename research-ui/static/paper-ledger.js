(function (root) {
  'use strict';

  // Paper-ledger statistics (虚拟持仓统计). Read-only: R is the ledger's own ret_r from the run engine.
  // Used by the live-monitor panel now and by the Model Review mode later.
  const EXIT_NAMES = {
    sl_normal: ['Stop hit', '止损/锁利线'],
    sl_gap: ['Gap stop', '跳空止损'],
    sl_intrabar_retrace: ['Same-bar pullback', '柱内回撤'],
    mfe_decel_exit: ['MFE stall exit', 'MFE 减速止盈'],
    trailing_profit_stop: ['Trailing stop', '移动锁利'],
    time: ['Held max bars', '持满根数'],
    open: ['Open', '持仓中'],
  };
  const filters = { dir: 'all', status: 'all', pair: 'all', symbol: 'all' };
  const esc = v => String(v ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const fmtR = r => (r == null || !Number.isFinite(Number(r))) ? '—' : `${r >= 0 ? '+' : ''}${Number(r).toFixed(2)}R`;
  const exitName = reason => EXIT_NAMES[reason] || [reason || '—', ''];
  const shortSymbol = s => String(s || '').replace('KQ.i@', '');

  function filterRows(rows, f = filters) {
    return (rows || []).filter(r => (f.dir === 'all' || r.direction === f.dir)
      && (f.status === 'all' || r.status === f.status)
      && (f.pair === 'all' || r.pair === f.pair)
      && (f.symbol === 'all' || r.symbol === f.symbol));
  }

  // Closed trades with a numeric R; a win is R > 0.
  function stats(rows) {
    const closed = (rows || []).filter(r => r.status === 'closed' && Number.isFinite(Number(r.ret_r)));
    const n = closed.length, wins = closed.filter(r => Number(r.ret_r) > 0).length;
    const sum = closed.reduce((a, r) => a + Number(r.ret_r), 0);
    return { n, wins, win: n ? wins / n : 0, avg: n ? sum / n : 0, sum };
  }

  function groupStats(rows, keyFn) {
    const groups = new Map();
    for (const r of rows || []) {
      if (r.status !== 'closed') continue;
      const k = keyFn(r);
      if (!groups.has(k)) groups.set(k, []);
      groups.get(k).push(r);
    }
    return [...groups.entries()].map(([k, list]) => [k, stats(list)]).sort((a, b) => b[1].n - a[1].n);
  }

  // Cumulative R of closed trades ordered by exit time, plus the largest peak-to-trough drop.
  function equity(rows) {
    const closed = (rows || []).filter(r => r.status === 'closed' && Number.isFinite(Number(r.ret_r)))
      .slice().sort((a, b) => (a.exit_time || 0) - (b.exit_time || 0));
    let cum = 0, peak = 0, maxDD = 0;
    const points = closed.map(r => {
      cum += Number(r.ret_r);
      peak = Math.max(peak, cum);
      maxDD = Math.max(maxDD, peak - cum);
      return { t: r.exit_time, v: cum };
    });
    return { points, maxDD };
  }

  function equitySvg(points) {
    if (!points.length) return '<div class="empty-copy">暂无已平仓交易</div>';
    const W = 900, H = 160, vals = points.map(p => p.v), mn = Math.min(0, ...vals), mx = Math.max(0, ...vals);
    const y = v => 8 + (mx - v) / ((mx - mn) || 1) * (H - 24), x = i => 8 + i * (W - 16) / Math.max(1, points.length - 1);
    const path = points.map((p, i) => (i ? 'L' : 'M') + x(i).toFixed(1) + ',' + y(p.v).toFixed(1)).join('');
    const last = points[points.length - 1].v;
    return `<svg class="pl-equity" viewBox="0 0 ${W} ${H}" role="img" aria-label="Equity in R">
      <line x1="0" x2="${W}" y1="${y(0)}" y2="${y(0)}" stroke="#cbd5e1" stroke-dasharray="3 3"/>
      <path d="${path}" fill="none" stroke="#2d6cdf" stroke-width="2"/>
      <text x="${W - 6}" y="${y(last) - 6}" text-anchor="end" font-size="11" fill="#2d6cdf">${fmtR(last)}</text></svg>`;
  }

  function groupTable(title, zh, groups) {
    return `<div class="pl-group"><div class="pl-group-title">${title} <span class="pl-zh">${zh}</span></div>
      <table class="lm-pos-table"><thead><tr><th></th><th>n</th><th>Win 胜率</th><th>Avg 平均</th><th>Sum 合计</th></tr></thead><tbody>
      ${groups.map(([k, s]) => `<tr><td>${esc(k)}</td><td>${s.n}</td><td>${(s.win * 100).toFixed(0)}%</td>
        <td class="${s.avg >= 0 ? 'up' : 'down'}">${fmtR(s.avg)}</td><td class="${s.sum >= 0 ? 'up' : 'down'}">${fmtR(s.sum)}</td></tr>`).join('')}
      </tbody></table></div>`;
  }

  function render(container, data, handlers = {}) {
    if (!container) return;
    if (!data) { container.innerHTML = '<div class="empty-copy">正在读取虚拟持仓…</div>'; return; }
    const all = data.rows || [], rows = filterRows(all), s = stats(rows), eq = equity(rows);
    const pairs = [...new Set(all.map(r => r.pair))].sort(), symbols = [...new Set(all.map(r => r.symbol))].sort();
    const mv = data.model_version || {};
    const seg = (key, val, en, zh) => `<button type="button" class="lm-subtab-btn ${filters[key] === val ? 'active' : ''}" data-pl-filter="${key}" data-pl-value="${val}">${en} <span class="pl-zh">${zh}</span></button>`;
    const card = (en, zh, v) => `<div class="pl-stat"><div class="pl-stat-k">${en} <span class="pl-zh">${zh}</span></div><div class="pl-stat-v">${v}</div></div>`;
    const list = rows.slice().sort((a, b) => (b.entry_time || 0) - (a.entry_time || 0));
    container.innerHTML = `
      <div class="pl-head">Model 模型: run ${esc(mv.run)} · ${esc(mv.entry_mode)} + ${esc(mv.sideways_filter)} + ${esc(mv.exit_mode)} + ${esc(mv.position_mode)} ·
        updated 更新 ${esc(String(data.updated_at || '').slice(0, 16).replace('T', ' '))} · <span class="pl-zh">R 直接用账本数字；看了这里就不是盲判</span></div>
      <div class="pl-filters">
        ${seg('dir', 'all', 'All', '全部')}${seg('dir', 'long', 'Long', '多')}${seg('dir', 'short', 'Short', '空')}
        <span class="pl-sep"></span>${seg('status', 'all', 'All', '全部')}${seg('status', 'open', 'Open', '持仓中')}${seg('status', 'closed', 'Closed', '已平仓')}
        <select data-pl-select="pair"><option value="all">All TF pairs 全部周期对</option>${pairs.map(p => `<option value="${esc(p)}" ${filters.pair === p ? 'selected' : ''}>${esc(p)}</option>`).join('')}</select>
        <select data-pl-select="symbol"><option value="all">All symbols 全部品种</option>${symbols.map(p => `<option value="${esc(p)}" ${filters.symbol === p ? 'selected' : ''}>${esc(shortSymbol(p))}</option>`).join('')}</select>
      </div>
      <div class="pl-stats">
        ${card('Trades', '笔数', rows.length)}${card('Open', '持仓中', rows.filter(r => r.status === 'open').length)}${card('Closed', '已平仓', s.n)}
        ${card('Win rate', '胜率', (s.win * 100).toFixed(1) + '%')}${card('Avg R', '平均', fmtR(s.avg))}${card('Sum R', '合计', fmtR(s.sum))}${card('Max drawdown', '最大回撤', fmtR(-eq.maxDD))}
      </div>
      <div class="pl-group-title">Equity in R, closed trades by exit time <span class="pl-zh">按 R 累计（按平仓时间）</span></div>
      ${equitySvg(eq.points)}
      <div class="pl-groups">
        ${groupTable('By direction', '按方向', groupStats(rows, r => r.direction === 'long' ? 'Long 多' : 'Short 空'))}
        ${groupTable('By TF pair', '按周期对', groupStats(rows, r => r.pair))}
        ${groupTable('By micro TF', '按小周期', groupStats(rows, r => r.timeframe))}
        ${groupTable('By symbol', '按品种', groupStats(rows, r => shortSymbol(r.symbol)))}
        ${groupTable('By exit', '按离场原因', groupStats(rows, r => exitName(r.exit_reason)[1] || exitName(r.exit_reason)[0]))}
      </div>
      <div class="pl-group-title">Trades 明细 (${list.length})</div>
      <table class="lm-pos-table"><thead><tr><th>Entry 入场</th><th>Symbol 品种</th><th>Pair 周期对</th><th>Side 方向</th><th>R</th><th>Exit 离场</th><th>Held 根数</th><th></th></tr></thead><tbody>
      ${list.map(r => `<tr><td>${esc(r.entry_dt)}</td><td>${esc(String(r.name || '').replace('加权指数', ''))}</td><td>${esc(r.pair)}</td>
        <td><span class="lm-tag ${r.direction === 'long' ? 'lm-long' : 'lm-short'}">${r.direction === 'long' ? '多' : '空'}</span></td>
        <td class="${Number(r.ret_r) >= 0 ? 'up' : 'down'}">${r.status === 'open' ? 'open ' : ''}${fmtR(r.ret_r)}</td>
        <td>${esc(exitName(r.exit_reason)[1])}</td><td>${r.bars_held ?? ''}</td>
        <td>${r.signal_id ? `<button type="button" class="secondary-btn lm-btn-sm" data-pl-open="${esc(r.signal_id)}">看图 →</button>` : ''}</td></tr>`).join('')}
      </tbody></table>`;
    container.onclick = e => {
      const f = e.target.closest('[data-pl-filter]');
      if (f) { filters[f.dataset.plFilter] = f.dataset.plValue; render(container, data, handlers); return; }
      const o = e.target.closest('[data-pl-open]');
      if (o && typeof handlers.onOpen === 'function') handlers.onOpen(o.dataset.plOpen);
    };
    container.onchange = e => {
      const sel = e.target.closest('[data-pl-select]');
      if (sel) { filters[sel.dataset.plSelect] = sel.value; render(container, data, handlers); }
    };
  }

  root.PaperLedgerUI = { filterRows, stats, groupStats, equity, render, filters };
  if (typeof module !== 'undefined' && module.exports) module.exports = root.PaperLedgerUI;
})(typeof window === 'undefined' ? globalThis : window);
