(function (root) {
  'use strict';

  const DEFAULT_TFS = ['2d', '1d', '240m', '120m', '60m', '30m', '15m', '10m', '5m'];
  const PER_POOL_ROW_LIMIT = 250;

  const $ = id => (typeof document !== 'undefined' ? document.getElementById(id) : null);
  const esc = v => String(v ?? '').replace(/[&<>"']/g, c => ({
    '&': '&amp;',
    '<': '&lt;',
    '>': '&gt;',
    '"': '&quot;',
    "'": '&#39;',
  }[c]));

  function shanghaiDateStr(offsetDays = 0) {
    const nowMs = Date.now() + 8 * 3600 * 1000 + offsetDays * 86400 * 1000;
    const d = new Date(nowMs);
    const y = d.getUTCFullYear();
    const m = String(d.getUTCMonth() + 1).padStart(2, '0');
    const day = String(d.getUTCDate()).padStart(2, '0');
    return `${y}-${m}-${day}`;
  }

  function createInitialState() {
    const end = shanghaiDateStr(0);
    const start = shanghaiDateStr(-4);
    return {
      open: false,
      loading: false,
      error: '',
      data: null,
      renderedRows: [],
      expandedPools: Object.create(null),
      query: {
        startDate: start,
        endDate: end,
        mode: 'as_of',
        enteredOnly: true,
        includeMt4: false,
        include3m: false,
        includeSessionTfs: false,
      },
      filters: {
        symbolContractId: 'ALL',
        search: '',
        side: 'ALL',
        timeframe: 'ALL',
      },
    };
  }

  const state = createInitialState();

  function buildTimeframesParam() {
    const tfs = DEFAULT_TFS.slice();
    if (state.query.includeSessionTfs) {
      tfs.push('s120m', 's60m', 's30m');
    }
    if (state.query.include3m) {
      tfs.push('3m');
    }
    return tfs;
  }

  function buildQueryUrl() {
    const params = new URLSearchParams();
    if (state.query.startDate) params.set('start_date', state.query.startDate);
    if (state.query.endDate) params.set('end_date', state.query.endDate);
    params.set('mode', state.query.mode || 'as_of');
    params.set('entered_only', state.query.mode === 'window' ? '1' : (state.query.enteredOnly ? '1' : '0'));
    params.set('include_mt4', state.query.includeMt4 ? '1' : '0');
    params.set('timeframes', buildTimeframesParam().join(','));
    return `/api/dynamic-state/pools?${params.toString()}`;
  }

  function resolveBadgeStyle(row) {
    if (row?.badge_style && typeof row.badge_style === 'object') {
      return {
        bg: row.badge_style.bg || '#f1f5f9',
        text: row.badge_style.text || '#475569',
        border: row.badge_style.border || '#94a3b8',
      };
    }
    const meta = root.DynamicMatrixUI?.KIND_META?.[row?.badge_kind];
    if (meta) {
      return {
        bg: meta.bg || '#f1f5f9',
        text: meta.text || '#475569',
        border: meta.border || '#94a3b8',
      };
    }
    return { bg: '#f1f5f9', text: '#475569', border: '#94a3b8' };
  }

  function collectSymbolOptions(data) {
    if (Array.isArray(data?.available_symbols) && data.available_symbols.length) {
      return data.available_symbols;
    }
    const byId = new Map();
    for (const pool of (data?.pools || [])) {
      for (const item of (pool.items || [])) {
        if (item.contract_id && !byId.has(item.contract_id)) {
          byId.set(item.contract_id, {
            contract_id: item.contract_id,
            symbol: item.symbol || item.contract_id,
            name: item.symbol_name || item.symbol || item.contract_id,
            source: item.source || '',
          });
        }
      }
    }
    return Array.from(byId.values());
  }

  function collectTimeframeOptions(data) {
    const qTfs = Array.isArray(data?.query?.timeframes) ? data.query.timeframes : [];
    const seen = new Set(qTfs);
    for (const pool of (data?.pools || [])) {
      for (const item of (pool.items || [])) {
        if (item.timeframe && !seen.has(item.timeframe)) {
          seen.add(item.timeframe);
        }
      }
    }
    return Array.from(seen);
  }

  function filterItems(items) {
    const qSearch = String(state.filters.search || '').trim().toLowerCase();
    const symFilter = state.filters.symbolContractId || 'ALL';
    const sideFilter = state.filters.side || 'ALL';
    const tfFilter = state.filters.timeframe || 'ALL';

    return (items || []).filter(item => {
      if (symFilter !== 'ALL' && item.contract_id !== symFilter) return false;
      if (sideFilter !== 'ALL') {
        const isLong = item.side === 'LONG' || Number(item.side_int) > 0;
        if (sideFilter === 'LONG' && !isLong) return false;
        if (sideFilter === 'SHORT' && isLong) return false;
      }
      if (tfFilter !== 'ALL' && item.timeframe !== tfFilter) return false;
      if (qSearch) {
        const hay = `${item.symbol_name || ''} ${item.symbol || ''} ${item.contract_id || ''}`.toLowerCase();
        if (!hay.includes(qSearch)) return false;
      }
      return true;
    }).slice().sort((a, b) => Number(b.entry_time || 0) - Number(a.entry_time || 0));
  }

  function renderPoolCard(pool, rowStore) {
    const allItems = Array.isArray(pool.items) ? pool.items : [];
    const filtered = filterItems(allItems);
    const isExpanded = Boolean(state.expandedPools[pool.id]);
    const visible = isExpanded ? filtered : filtered.slice(0, PER_POOL_ROW_LIMIT);
    const hasMore = filtered.length > visible.length;

    const countText = filtered.length === allItems.length
      ? `${allItems.length}`
      : `${filtered.length}/${allItems.length}`;

    let bodyHtml;
    if (!state.data) {
      bodyHtml = '<div class="dp-empty">尚未取数</div>';
    } else if (!filtered.length) {
      bodyHtml = '<div class="dp-empty">暂无符合当前条件的标的</div>';
    } else {
      const rowsHtml = visible.map(row => {
        const rowIdx = rowStore.push(row) - 1;
        const st = resolveBadgeStyle(row);
        const badgeText = row.badge_text || row.badge_kind || '状态';
        const isLong = row.side === 'LONG' || Number(row.side_int) > 0;
        const dirClass = isLong ? 'dp-dir-long' : 'dp-dir-short';
        const dirText = isLong ? '多' : '空';
        const opp120 = Number(row.opposing_macro_ma) === 120
          ? '<span class="dp-warn-tag" title="逆 120 均线大方向">⚠️逆120</span>'
          : '';
        const wideHtml = row.wide_corridor_hint
          ? `<div class="dp-wide-sub">${esc(row.wide_corridor_hint)}</div>`
          : '';
        const endedTag = row.is_active === false
          ? `<span class="dp-ended-tag" title="退出于 ${esc(row.exit_time_str || '')}">已结束</span>`
          : '';
        const tfLabel = row.timeframe_label || row.timeframe || '';
        const symName = row.symbol_name || row.symbol || row.contract_id || '';
        const entryTip = row.last_time_str ? `最新至 ${row.last_time_str}` : '';

        return `<tr>
          <td><span class="dyn-badge dp-badge" style="background:${esc(st.bg)};color:${esc(st.text)};border-color:${esc(st.border)}">${esc(badgeText)}</span></td>
          <td class="dp-sym" title="${esc(row.contract_id || '')}">${esc(symName)}</td>
          <td class="dp-tf">${esc(tfLabel)}</td>
          <td><span class="${dirClass}">${dirText}</span></td>
          <td class="dp-ma" title="${esc(row.wide_corridor_hint || '')}"><span>${esc(row.ma_group_label || '—')}</span>${opp120}${wideHtml}</td>
          <td class="dp-time" title="${esc(entryTip)}">${esc(row.entry_time_str || '')}</td>
          <td class="dp-dur">${esc(row.duration_text || `${row.duration_bars || 1}根`)}${endedTag}</td>
          <td><button type="button" class="pl-link dp-jump-btn" data-dp-jump-idx="${rowIdx}">看图</button></td>
        </tr>`;
      }).join('');

      bodyHtml = `<table class="dp-table">
        <thead><tr>
          <th>状态</th><th>品种</th><th>周期</th><th>方向</th><th>均线组</th><th>进入时间</th><th>持续</th><th>看图</th>
        </tr></thead>
        <tbody>${rowsHtml}</tbody>
      </table>${hasMore ? `<div class="dp-more-wrap"><button type="button" class="quiet-btn dp-expand-btn" data-dp-expand="${esc(pool.id)}">展开全部 ${filtered.length} 条（当前前 ${visible.length} 条）</button></div>` : ''}`;
    }

    return `<article class="dp-card dp-section-${esc(pool.section || 'other')}" data-dp-pool-id="${esc(pool.id)}">
      <header class="dp-card-head">
        <div class="dp-card-title-wrap">
          <h3>${esc(pool.title || pool.id)}</h3>
          ${pool.subtitle ? `<small>${esc(pool.subtitle)}</small>` : ''}
        </div>
        <span class="dp-count">${esc(countText)}</span>
      </header>
      <div class="dp-card-body">${bodyHtml}</div>
    </article>`;
  }

  function renderSection(title, pools, rowStore) {
    if (!pools.length) return '';
    const ordered = pools.slice().sort((a, b) => Number(a.order ?? 999) - Number(b.order ?? 999));
    return `<section class="dp-section">
      <div class="dp-section-head"><h2>${esc(title)}</h2></div>
      <div class="dp-grid">${ordered.map(p => renderPoolCard(p, rowStore)).join('')}</div>
    </section>`;
  }

  function render() {
    const page = $('dynamicPoolsPage');
    if (!page || !state.open) return;

    const data = state.data;
    const symOpts = collectSymbolOptions(data);
    const tfOpts = collectTimeframeOptions(data);
    const isWindowMode = state.query.mode === 'window';

    const summary = data?.summary;
    const statusText = state.loading
      ? '正在扫描全品种×多周期（纯手动取数）…'
      : state.error
        ? `取数失败：${state.error}`
        : data
          ? `版本 ${esc(data.version || '')} · 生成 ${esc(data.generated_at || '')} · 机会 ${summary?.opportunity_items ?? 0} / 风险 ${summary?.risk_items ?? 0} · 已扫 ${summary?.scanned_series ?? 0} 序列`
          : '点击右上「↻ 刷新取数」拉取动态矩阵池（不自动轮询）';

    const rowStore = [];
    let bodyHtml = '';
    if (!data && !state.loading && !state.error) {
      bodyHtml = `<div class="dp-placeholder">
        <strong>看盘池已就绪（手动取数模式）</strong>
        <p>选定日期区间与范围后，点击「↻ 刷新取数」扫描全市场。返回工作台后再进来会保留当前结果，不自动重刷。</p>
      </div>`;
    } else if (data) {
      const pools = Array.isArray(data.pools) ? data.pools : [];
      const oppPools = pools.filter(p => p.section === 'opportunity');
      const riskPools = pools.filter(p => p.section === 'risk');
      const extraPools = pools.filter(p => p.section !== 'opportunity' && p.section !== 'risk');
      bodyHtml = [
        renderSection('📈 机会 / 顺势看盘池', oppPools, rowStore),
        renderSection('🛡️ 风险 / 防追与离场预警池', riskPools, rowStore),
        renderSection('🧩 其他池', extraPools, rowStore),
      ].filter(Boolean).join('');
      if (!bodyHtml) {
        bodyHtml = '<div class="dp-placeholder">后端未返回任何看盘池定义。</div>';
      }
    }
    state.renderedRows = rowStore;

    const skippedNotice = (data?.skipped?.length)
      ? `<details class="dp-skipped"><summary>已安全跳过 ${data.skipped.length} 个不支持或数据不足序列（例如 MT4 无 2d/120m/10m/3m/s* 交易节周期）</summary><ul>${data.skipped.slice(0, 40).map(s => `<li><code>${esc(s.contract_id)}</code> ${esc(s.timeframe)}: ${esc(s.reason)}</li>`).join('')}</ul></details>`
      : '';

    page.innerHTML = `
      <div class="dp-toolbar">
        <div class="dp-toolbar-row">
          <div class="dp-title-block">
            <strong>🌀 动态矩阵池</strong>
            <span class="dp-status${state.error ? ' err' : ''}">${statusText}</span>
          </div>
          <div class="dp-actions">
            <button type="button" id="dpRefreshBtn" class="primary-btn" ${state.loading ? 'disabled' : ''}>${state.loading ? '加载中…' : '↻ 刷新取数'}</button>
            <button type="button" id="dpCloseBtn" class="secondary-btn">✕ 返回工作台 (Esc)</button>
          </div>
        </div>
        <div class="dp-toolbar-row dp-controls">
          <label class="dp-field"><span>起</span><input type="date" id="dpStartDate" value="${esc(state.query.startDate)}"></label>
          <label class="dp-field"><span>止</span><input type="date" id="dpEndDate" value="${esc(state.query.endDate)}"></label>
          <label class="dp-field"><span>口径</span>
            <select id="dpMode">
              <option value="as_of"${state.query.mode === 'as_of' ? ' selected' : ''}>截止日仍活跃 (as_of)</option>
              <option value="window"${state.query.mode === 'window' ? ' selected' : ''}>区间内全部新进 (window)</option>
            </select>
          </label>
          <label class="dp-check" title="仅保留进入时间在起止日期内的标的；window 模式下始终仅区间内新进">
            <input type="checkbox" id="dpEnteredOnly" ${isWindowMode || state.query.enteredOnly ? 'checked' : ''} ${isWindowMode ? 'disabled' : ''}> 仅看区间内新进
          </label>
          <label class="dp-check"><input type="checkbox" id="dpIncludeMt4" ${state.query.includeMt4 ? 'checked' : ''}> 含 MT4 外盘 (XAU/OIL/CNH)</label>
          <label class="dp-check"><input type="checkbox" id="dpInclude3m" ${state.query.include3m ? 'checked' : ''}> 含 3m</label>
          <label class="dp-check" title="s30m/s60m/s120m 按 15m 交易节拼接；30m/60m/120m 为天勤原生钟点切分">
            <input type="checkbox" id="dpIncludeSessionTfs" ${state.query.includeSessionTfs ? 'checked' : ''}> 含交易节 s30m/s60m/s120m
          </label>
          <span class="dp-tf-note">注：交易节 s30m/s60m/s120m 与钟点 30m/60m/120m 独立区分</span>
        </div>
        <div class="dp-toolbar-row dp-filters">
          <label class="dp-field"><span>品种筛选</span>
            <select id="dpSymbolSelect">
              <option value="ALL">全部品种</option>
              ${symOpts.map(s => `<option value="${esc(s.contract_id)}"${state.filters.symbolContractId === s.contract_id ? ' selected' : ''}>${esc(s.name)} (${esc(s.symbol)})</option>`).join('')}
            </select>
          </label>
          <label class="dp-field"><span>关键字</span><input type="search" id="dpSymbolSearch" value="${esc(state.filters.search)}" placeholder="搜品种 / 代码"></label>
          <label class="dp-field"><span>方向</span>
            <select id="dpSideFilter">
              <option value="ALL"${state.filters.side === 'ALL' ? ' selected' : ''}>全部</option>
              <option value="LONG"${state.filters.side === 'LONG' ? ' selected' : ''}>仅多头 (红)</option>
              <option value="SHORT"${state.filters.side === 'SHORT' ? ' selected' : ''}>仅空头 (绿)</option>
            </select>
          </label>
          <label class="dp-field"><span>周期</span>
            <select id="dpTfFilter">
              <option value="ALL">全部周期</option>
              ${tfOpts.map(tf => `<option value="${esc(tf)}"${state.filters.timeframe === tf ? ' selected' : ''}>${esc(tf)}</option>`).join('')}
            </select>
          </label>
        </div>
      </div>
      ${bodyHtml}
      ${skippedNotice}
    `;
  }

  function open() {
    if (root.IncubatorBoardUI?.isOpen?.()) {
      try { root.IncubatorBoardUI.close(); } catch (_) {}
    }
    if (root.ModelReviewUI?.closeLedgerPage) {
      try { root.ModelReviewUI.closeLedgerPage(); } catch (_) {}
    }
    state.open = true;
    const ws = $('workspaceLayout');
    if (ws) ws.hidden = true;
    const page = $('dynamicPoolsPage');
    if (page) page.hidden = false;
    const btn = $('dynamicPoolsToggleBtn');
    if (btn) {
      btn.classList?.add('active');
      btn.setAttribute?.('aria-pressed', 'true');
    }
    render();
  }

  function close() {
    state.open = false;
    const page = $('dynamicPoolsPage');
    if (page) page.hidden = true;
    const ws = $('workspaceLayout');
    if (ws) ws.hidden = false;
    const btn = $('dynamicPoolsToggleBtn');
    if (btn) {
      btn.classList?.remove('active');
      btn.setAttribute?.('aria-pressed', 'false');
    }
    try {
      if (typeof Event === 'function' && root.dispatchEvent) {
        root.dispatchEvent(new Event('resize'));
      }
    } catch (_) {}
  }

  async function refresh() {
    if (state.loading) return false;
    state.loading = true;
    state.error = '';
    render();
    try {
      const fetchFn = root.fetch || (typeof fetch === 'function' ? fetch : null);
      if (!fetchFn) throw new Error('fetch unavailable');
      const res = await fetchFn(buildQueryUrl());
      let body = null;
      try { body = await res.json(); } catch (_) {}
      if (!res.ok) {
        throw new Error(body?.detail || body?.error || `HTTP ${res.status}`);
      }
      state.data = body;
      return body;
    } catch (err) {
      state.error = err?.message || String(err);
      return false;
    } finally {
      state.loading = false;
      render();
    }
  }

  async function jumpToRow(row) {
    if (!row || !row.contract_id || !row.timeframe) return false;
    // ① 先关闭看盘池并恢复工作台容器，防止图表宽度为 0
    close();
    // ② 确保开启动态均线状态覆盖层
    const cb = $('showDynamicStateOnChart');
    if (cb && !cb.checked) {
      cb.checked = true;
      try {
        if (typeof Event === 'function' && cb.dispatchEvent) {
          cb.dispatchEvent(new Event('change'));
        }
      } catch (_) {}
    }
    // ③ 按需切合约、切周期（先合约后周期，用户取消时中止）
    const ui = root.ResearchUI;
    if (ui?.currentContractId?.() !== row.contract_id && ui?.selectContract) {
      const ok = await ui.selectContract(row.contract_id);
      if (ok === false) return false;
    }
    if (ui?.currentTimeframe?.() !== row.timeframe && ui?.selectTimeframe) {
      const ok = await ui.selectTimeframe(row.timeframe);
      if (ok === false) return false;
    }
    // ④ 跳到进入 K 线并选中胶囊 + 高亮持续段（必须在切图完成之后执行）
    if (row.entry_time != null) {
      const endTime = row.exit_time ?? row.last_time ?? row.entry_time;
      const dm = root.DynamicMatrixUI;
      const lockTime = dm?.resolveFocusPillTime?.(row.entry_time, endTime) ?? row.entry_time;
      ui?.jumpChartToTime?.(lockTime);
      dm?.setFocusRange?.(row.entry_time, endTime, {
        badgeText: row.badge_text || '',
        badgeStyle: row.badge_style || null,
      });
      dm?.setLockedTime?.(lockTime);
      if (typeof root.requestAnimationFrame === 'function') {
        root.requestAnimationFrame(() => {
          ui?.jumpChartToTime?.(lockTime);
          dm?.drawOverlay?.();
        });
      }
    }
    return true;
  }

  function bindEvents() {
    $('dynamicPoolsToggleBtn')?.addEventListener('click', () => {
      if (state.open) close();
      else open();
    });

    $('modelReviewToggleBtn')?.addEventListener('click', () => {
      if (state.open) close();
    });

    const page = $('dynamicPoolsPage');
    if (page) {
      let composingSearch = false;
      page.addEventListener('compositionstart', e => {
        if (e.target?.id === 'dpSymbolSearch') composingSearch = true;
      });
      page.addEventListener('compositionend', e => {
        if (e.target?.id === 'dpSymbolSearch') {
          composingSearch = false;
          state.filters.search = e.target.value || '';
          render();
          const inp = $('dpSymbolSearch');
          if (inp && inp.focus) {
            inp.focus();
            try { inp.setSelectionRange(inp.value.length, inp.value.length); } catch (_) {}
          }
        }
      });

      page.addEventListener('change', e => {
        const t = e.target;
        if (!t || !t.id) return;
        if (t.id === 'dpStartDate') state.query.startDate = t.value;
        else if (t.id === 'dpEndDate') state.query.endDate = t.value;
        else if (t.id === 'dpMode') { state.query.mode = t.value || 'as_of'; render(); }
        else if (t.id === 'dpEnteredOnly') state.query.enteredOnly = Boolean(t.checked);
        else if (t.id === 'dpIncludeMt4') state.query.includeMt4 = Boolean(t.checked);
        else if (t.id === 'dpInclude3m') state.query.include3m = Boolean(t.checked);
        else if (t.id === 'dpIncludeSessionTfs') state.query.includeSessionTfs = Boolean(t.checked);
        else if (t.id === 'dpSymbolSelect') { state.filters.symbolContractId = t.value || 'ALL'; render(); }
        else if (t.id === 'dpSideFilter') { state.filters.side = t.value || 'ALL'; render(); }
        else if (t.id === 'dpTfFilter') { state.filters.timeframe = t.value || 'ALL'; render(); }
      });

      page.addEventListener('input', e => {
        if (e.target?.id === 'dpSymbolSearch') {
          if (composingSearch || e.isComposing) return;
          state.filters.search = e.target.value || '';
          render();
          const inp = $('dpSymbolSearch');
          if (inp && inp.focus) {
            inp.focus();
            try { inp.setSelectionRange(inp.value.length, inp.value.length); } catch (_) {}
          }
        }
      });

      page.addEventListener('click', e => {
        if (e.target?.id === 'dpRefreshBtn') {
          void refresh();
          return;
        }
        if (e.target?.id === 'dpCloseBtn') {
          close();
          return;
        }
        const expBtn = e.target?.closest?.('[data-dp-expand]');
        if (expBtn) {
          state.expandedPools[expBtn.dataset.dpExpand] = true;
          render();
          return;
        }
        const jumpBtn = e.target?.closest?.('[data-dp-jump-idx]');
        if (jumpBtn) {
          const idx = Number(jumpBtn.dataset.dpJumpIdx);
          const row = state.renderedRows[idx];
          if (row) void jumpToRow(row);
        }
      });
    }

    if (typeof document !== 'undefined' && document.addEventListener) {
      document.addEventListener('keydown', e => {
        if (state.open && e.key === 'Escape') {
          e.preventDefault?.();
          close();
        }
      });
    }
  }

  function start() {
    bindEvents();
    if (root.location?.hash === '#dynamic-pools') {
      open();
    }
  }

  if (typeof document !== 'undefined') {
    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start);
    else start();
  }

  const apiObj = {
    open,
    close,
    isOpen: () => Boolean(state.open),
    refresh,
    render,
    jumpToRow,
    buildQueryUrl,
    filterItems,
    getState: () => state,
    resetStateForTest: () => {
      const fresh = createInitialState();
      Object.assign(state, fresh);
    },
  };

  root.DynamicPoolsUI = apiObj;
  if (typeof module !== 'undefined' && module.exports) module.exports = apiObj;
})(typeof window === 'undefined' ? globalThis : window);
