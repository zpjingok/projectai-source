(function (root) {
  'use strict';

  const CANONICAL_TFS = ['5m', '10m', '15m', '30m', '60m', '120m', '240m', '1d', '2d'];

  const state = {
    open: false,
    loading: false,
    error: '',
    view: 'matrix', // 'matrix' | 'feed'
    filters: {
      strategy: 'ALL',
      kind: 'ALL',
      direction: 'ALL',
      tf: 'ALL',
      windowDays: 'ALL',
      query: '',
    },
  };

  let visibleSignals = [];
  let searchTimer = null;

  const $ = id => root.document?.getElementById?.(id) || null;
  const normSym = s => String(s || '').replace(/^tianqin:/i, '').trim();

  function esc(val) {
    return String(val ?? '')
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;');
  }

  function shortSym(sym) {
    const clean = normSym(sym);
    const at = clean.indexOf('@');
    return at >= 0 ? clean.slice(at + 1) : clean;
  }

  function fmtTimeShort(sig) {
    const dt = String(sig?.trigger_dt || '').trim();
    if (dt.length >= 16) return dt.slice(5, 16);
    if (dt) return dt;
    const ts = Number(sig?.signal_time);
    if (!Number.isFinite(ts) || ts <= 0) return '';
    const d = new Date(ts * 1000);
    const pad = n => String(n).padStart(2, '0');
    return `${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}`;
  }

  function fmtStatusResult(sig) {
    const res = sig?.model || sig?.result;
    if (!res) return '待跟踪';
    if (res.status === 'open') {
      return Number.isFinite(Number(res.R)) ? `持仓 ${Number(res.R) >= 0 ? '+' : ''}${Number(res.R).toFixed(2)}R` : '持仓中';
    }
    const rVal = res.net_2t_r ?? res.R;
    if (Number.isFinite(Number(rVal))) {
      const n = Number(rVal);
      return `已平 ${n >= 0 ? '+' : ''}${n.toFixed(2)}R`;
    }
    return res.status ? String(res.status) : '—';
  }

  function getPayload() {
    return root.IncubatorSignalsUI?.state?.data || null;
  }

  function filterSignals(signals, filters = state.filters, nowSec = Math.floor(Date.now() / 1000)) {
    const list = Array.isArray(signals) ? signals : [];
    const f = filters || {};
    const strat = String(f.strategy || 'ALL');
    const kind = String(f.kind || 'ALL');
    const dir = String(f.direction || 'ALL').toLowerCase();
    const tf = String(f.tf || 'ALL').toLowerCase();
    const winDays = Number(f.windowDays);
    const minTs = Number.isFinite(winDays) && winDays > 0 ? nowSec - winDays * 86400 : null;
    const q = String(f.query || '').trim().toLowerCase();

    return list
      .filter(s => {
        if (!s) return false;
        if (strat !== 'ALL' && s.strategy_id !== strat) return false;
        const sKind = s.signal_kind || 'entry';
        if (kind !== 'ALL' && sKind !== kind) return false;
        if (dir !== 'all' && String(s.direction || '').toLowerCase() !== dir) return false;
        if (tf !== 'all' && String(s.micro_tf || '').toLowerCase() !== tf) return false;
        if (minTs != null && Number(s.signal_time || 0) < minTs) return false;
        if (q) {
          const hay = [s.symbol, s.name, s.label, s.strategy_id, s.note, s.micro_tf]
            .filter(Boolean)
            .join(' ')
            .toLowerCase();
          if (!hay.includes(q)) return false;
        }
        return true;
      })
      .sort((a, b) => Number(b.signal_time || 0) - Number(a.signal_time || 0));
  }

  function buildMatrix(signals) {
    const list = Array.isArray(signals) ? signals : [];
    const tfSet = new Set();
    const rowMap = new Map();

    for (const s of list) {
      if (!s) continue;
      const sym = normSym(s.symbol);
      const tf = String(s.micro_tf || '').trim().toLowerCase();
      if (!sym || !tf) continue;
      tfSet.add(tf);
      if (!rowMap.has(sym)) {
        rowMap.set(sym, {
          symbol: sym,
          shortSymbol: shortSym(sym),
          name: s.name || '',
          cells: new Map(),
          latestTime: 0,
          total: 0,
        });
      }
      const row = rowMap.get(sym);
      if (!row.name && s.name) row.name = s.name;
      const ts = Number(s.signal_time || 0);
      if (ts > row.latestTime) row.latestTime = ts;
      row.total += 1;
      if (!row.cells.has(tf)) row.cells.set(tf, []);
      row.cells.get(tf).push(s);
    }

    const extraTfs = [...tfSet].filter(t => !CANONICAL_TFS.includes(t)).sort();
    const timeframes = [...CANONICAL_TFS.filter(t => tfSet.has(t)), ...extraTfs];
    const rows = [...rowMap.values()].sort((a, b) => b.latestTime - a.latestTime || a.symbol.localeCompare(b.symbol));
    for (const row of rows) {
      for (const arr of row.cells.values()) {
        arr.sort((a, b) => Number(b.signal_time || 0) - Number(a.signal_time || 0));
      }
    }
    return { timeframes, rows };
  }

  function pillClass(sig) {
    const k = sig?.signal_kind || 'entry';
    if (k === 'exit_alert') return 'inc-pill inc-pill-exit';
    if (k === 'pattern_box') return 'inc-pill inc-pill-pattern';
    const d = String(sig?.direction || '').toLowerCase();
    if (d === 'long') return 'inc-pill inc-pill-long';
    if (d === 'short') return 'inc-pill inc-pill-short';
    return 'inc-pill';
  }

  function renderMatrixHtml(signals) {
    const { timeframes, rows } = buildMatrix(signals);
    if (!rows.length) {
      return '<div class="inc-empty">当前筛选条件下没有预备役信号。</div>';
    }
    const headerCells = timeframes.map(tf => `<th>${esc(tf)}</th>`).join('');
    const bodyRows = rows
      .map(row => {
        const label = row.name ? `${esc(row.name)} <small>${esc(row.shortSymbol)}</small>` : `<span>${esc(row.shortSymbol)}</span>`;
        const cellsHtml = timeframes
          .map(tf => {
            const cellSigs = row.cells.get(tf) || [];
            if (!cellSigs.length) return '<td class="inc-cell-empty">—</td>';
            const pills = cellSigs
              .map(sig => {
                const idx = visibleSignals.indexOf(sig);
                const sKind = sig.signal_kind || 'entry';
                const prefix = sKind === 'exit_alert' ? '⚠️' : sKind === 'pattern_box' ? '📦' : '🧪';
                const dirMark = sig.direction === 'long' ? '多' : sig.direction === 'short' ? '空' : '';
                const name = sig.strategy_id || sig.label || '预备役';
                const tm = fmtTimeShort(sig);
                const tip = [name, sig.label && sig.label !== name ? sig.label : '', dirMark, fmtTimeShort(sig), sig.note || ''].filter(Boolean).join(' · ');
                return `<button type="button" class="${pillClass(sig)}" data-inc-idx="${idx}" title="${esc(tip)}">${prefix} <b>${esc(name)}</b>${dirMark ? ` ${dirMark}` : ''} <span>${esc(tm)}</span></button>`;
              })
              .join('');
            return `<td><div class="inc-cell-list">${pills}</div></td>`;
          })
          .join('');
        return `<tr><th class="inc-sym-col">${label}</th>${cellsHtml}</tr>`;
      })
      .join('');
    return `
      <div class="inc-matrix-wrap">
        <table class="inc-matrix-table">
          <thead><tr><th class="inc-sym-col">品种</th>${headerCells}</tr></thead>
          <tbody>${bodyRows}</tbody>
        </table>
      </div>
    `;
  }

  function renderFeedHtml(signals) {
    if (!signals.length) {
      return '<div class="inc-empty">当前筛选条件下没有预备役信号。</div>';
    }
    const rows = signals
      .map((sig, idx) => {
        const sKind = sig.signal_kind || 'entry';
        const kindLabel = sKind === 'exit_alert' ? '⚠️ 离场观察' : sKind === 'pattern_box' ? '📦 形态识别' : '🧪 入场';
        const dirLabel = sig.direction === 'long' ? '<span class="inc-dir-long">做多</span>' : sig.direction === 'short' ? '<span class="inc-dir-short">做空</span>' : '—';
        const symText = sig.name ? `${esc(sig.name)} (${esc(shortSym(sig.symbol))})` : esc(shortSym(sig.symbol));
        return `
          <tr class="inc-feed-row" data-inc-idx="${idx}">
            <td>${esc(fmtTimeShort(sig) || sig.trigger_dt || '—')}</td>
            <td>${symText}</td>
            <td>${esc(sig.micro_tf || '—')}</td>
            <td>${dirLabel}</td>
            <td title="${esc(sig.label || '')}"><strong>${esc(sig.strategy_id || sig.label || '—')}</strong></td>
            <td>${kindLabel}</td>
            <td>${esc(fmtStatusResult(sig))}</td>
            <td class="inc-note-cell">${esc(sig.note || '')}</td>
            <td><button type="button" class="quiet-btn inc-jump-btn" data-inc-idx="${idx}">看图 →</button></td>
          </tr>
        `;
      })
      .join('');
    return `
      <div class="inc-matrix-wrap">
        <table class="inc-feed-table">
          <thead><tr><th>触发时间</th><th>品种</th><th>周期</th><th>方向</th><th>预备役策略</th><th>类型</th><th>跟踪状态</th><th>说明</th><th>操作</th></tr></thead>
          <tbody>${rows}</tbody>
        </table>
      </div>
    `;
  }

  function render() {
    const page = $('incubatorBoardPage');
    if (!page || !state.open) return;

    const payload = getPayload();
    const strategies = Array.isArray(payload?.strategies) ? payload.strategies : [];
    const allSignals = Array.isArray(payload?.signals) ? payload.signals : [];
    visibleSignals = filterSignals(allSignals, state.filters);

    const stratOpts = strategies.length
      ? strategies.map(s => `<option value="${esc(s.id)}"${state.filters.strategy === s.id ? ' selected' : ''}>${esc(s.id)}</option>`).join('')
      : [...new Set(allSignals.map(s => s?.strategy_id).filter(Boolean))]
          .map(id => `<option value="${esc(id)}"${state.filters.strategy === id ? ' selected' : ''}>${esc(id)}</option>`)
          .join('');
    const allTfs = [...new Set(allSignals.map(s => String(s?.micro_tf || '').trim().toLowerCase()).filter(Boolean))];
    const tfOpts = [
      ...CANONICAL_TFS.filter(t => allTfs.includes(t)),
      ...allTfs.filter(t => !CANONICAL_TFS.includes(t)).sort(),
    ];

    const errMsg = state.error || root.IncubatorSignalsUI?.state?.error || '';
    const selectedStrategy = strategies.find(s => s.id === state.filters.strategy);
    const snapshotTime = selectedStrategy ? selectedStrategy.updated_at : payload?.updated_at;
    const snapshotLabel = snapshotTime
      ? ` · ${selectedStrategy ? '本轨快照' : '最新快照'} ${esc(String(snapshotTime).replace('T', ' ').slice(0, 19))}（北京时间）`
      : '';
    const statusText = state.loading
      ? '正在拉取预备役信号…'
      : errMsg
        ? `取数失败：${esc(errMsg)}`
        : payload
          ? `策略 ${strategies.length} · 信号 ${visibleSignals.length}/${allSignals.length}${snapshotLabel}`
          : '暂无预备役数据，可点击「↻ 刷新」拉取';

    const contentHtml = state.view === 'feed' ? renderFeedHtml(visibleSignals) : renderMatrixHtml(visibleSignals);

    page.innerHTML = `
      <div class="dp-toolbar">
        <div class="dp-toolbar-row">
          <div class="dp-title-block">
            <strong>🧪 预备役看板</strong>
            <span class="dp-status${errMsg ? ' err' : ''}">${statusText}</span>
          </div>
          <div class="dp-actions">
            <div class="inc-view-switch" role="group" aria-label="看板视图">
              <button type="button" id="incViewMatrixBtn" class="quiet-btn${state.view === 'matrix' ? ' active' : ''}">矩阵视图</button>
              <button type="button" id="incViewFeedBtn" class="quiet-btn${state.view === 'feed' ? ' active' : ''}">信号流视图</button>
            </div>
            <button type="button" id="incRefreshBtn" class="primary-btn"${state.loading ? ' disabled' : ''}>${state.loading ? '加载中…' : '↻ 刷新'}</button>
            <button type="button" id="incCloseBtn" class="quiet-btn">✕ 返回行情图</button>
          </div>
        </div>
        <div class="dp-filters">
          <label class="dp-field"><span>策略</span>
            <select id="incStrategyFilter">
              <option value="ALL"${state.filters.strategy === 'ALL' ? ' selected' : ''}>全部策略</option>
              ${stratOpts}
            </select>
          </label>
          <label class="dp-field"><span>类型</span>
            <select id="incKindFilter">
              <option value="ALL"${state.filters.kind === 'ALL' ? ' selected' : ''}>全部</option>
              <option value="pattern_box"${state.filters.kind === 'pattern_box' ? ' selected' : ''}>形态识别</option>
              <option value="entry"${state.filters.kind === 'entry' ? ' selected' : ''}>入场信号</option>
              <option value="exit_alert"${state.filters.kind === 'exit_alert' ? ' selected' : ''}>离场观察</option>
            </select>
          </label>
          <label class="dp-field"><span>方向</span>
            <select id="incDirectionFilter">
              <option value="ALL"${state.filters.direction === 'ALL' ? ' selected' : ''}>全部</option>
              <option value="long"${state.filters.direction === 'long' ? ' selected' : ''}>仅做多</option>
              <option value="short"${state.filters.direction === 'short' ? ' selected' : ''}>仅做空</option>
            </select>
          </label>
          <label class="dp-field"><span>周期</span>
            <select id="incTfFilter">
              <option value="ALL"${state.filters.tf === 'ALL' ? ' selected' : ''}>全部周期</option>
              ${tfOpts.map(tf => `<option value="${esc(tf)}"${state.filters.tf === tf ? ' selected' : ''}>${esc(tf)}</option>`).join('')}
            </select>
          </label>
          <label class="dp-field"><span>时间窗</span>
            <select id="incWindowFilter">
              <option value="1"${state.filters.windowDays === '1' ? ' selected' : ''}>近 24 小时</option>
              <option value="3"${state.filters.windowDays === '3' ? ' selected' : ''}>近 3 天</option>
              <option value="7"${state.filters.windowDays === '7' ? ' selected' : ''}>近 7 天</option>
              <option value="ALL"${state.filters.windowDays === 'ALL' ? ' selected' : ''}>全部</option>
            </select>
          </label>
          <label class="dp-field dp-field-search"><span>搜索</span>
            <input id="incSearchInput" type="search" value="${esc(state.filters.query)}" placeholder="品种 / 策略 / 备注">
          </label>
        </div>
      </div>
      ${contentHtml}
    `;
  }

  async function refresh() {
    if (state.loading) return false;
    state.loading = true;
    state.error = '';
    render();
    try {
      if (!root.IncubatorSignalsUI?.refresh) {
        throw new Error('IncubatorSignalsUI unavailable');
      }
      await root.IncubatorSignalsUI.refresh({ silent: false, force: true });
      state.error = root.IncubatorSignalsUI?.state?.error || '';
      return true;
    } catch (err) {
      state.error = String(err?.message || err);
      return false;
    } finally {
      state.loading = false;
      render();
    }
  }

  function open() {
    if (root.DynamicPoolsUI?.isOpen?.() || root.DynamicPoolsUI?.getState?.()?.open || root.DynamicPoolsUI?.state?.open) {
      try { root.DynamicPoolsUI.close(); } catch (_) {}
    }
    if (root.ModelReviewUI?.closeLedgerPage) {
      try { root.ModelReviewUI.closeLedgerPage(); } catch (_) {}
    }
    state.open = true;
    const ws = $('workspaceLayout');
    if (ws) ws.hidden = true;
    const page = $('incubatorBoardPage');
    if (page) page.hidden = false;
    const btn = $('incubatorBoardToggleBtn');
    if (btn) {
      btn.classList?.add('active');
      btn.setAttribute?.('aria-pressed', 'true');
    }
    render();
    if (!getPayload() && root.IncubatorSignalsUI?.refresh) {
      void refresh();
    }
  }

  function close() {
    state.open = false;
    const page = $('incubatorBoardPage');
    if (page) page.hidden = true;
    const ws = $('workspaceLayout');
    if (ws) ws.hidden = false;
    const btn = $('incubatorBoardToggleBtn');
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

  function toggle() {
    if (state.open) close();
    else open();
  }

  function isOpen() {
    return Boolean(state.open);
  }

  async function jumpToSignal(sig) {
    if (!sig || !sig.symbol || !sig.micro_tf) return false;
    close();

    const cb = $('showIncubatorSignalsOnChart');
    if (cb && !cb.checked) {
      cb.checked = true;
      try {
        if (typeof Event === 'function' && cb.dispatchEvent) {
          cb.dispatchEvent(new Event('change'));
        }
      } catch (_) {}
    }

    const ui = root.ResearchUI;
    const contractId = sig.contract_id || ('tianqin:' + normSym(sig.symbol));
    if (ui?.currentContractId?.() !== contractId && ui?.selectContract) {
      const ok = await ui.selectContract(contractId);
      if (ok === false) return false;
    }
    if (ui?.currentTimeframe?.() !== sig.micro_tf && ui?.selectTimeframe) {
      const ok = await ui.selectTimeframe(sig.micro_tf);
      if (ok === false) return false;
    }
    if (sig.signal_time != null) {
      ui?.jumpChartToTime?.(sig.signal_time);
    }
    root.IncubatorSignalsUI?.previewOnChart?.(sig.id);
    if (typeof root.requestAnimationFrame === 'function' && sig.signal_time != null) {
      root.requestAnimationFrame(() => {
        ui?.jumpChartToTime?.(sig.signal_time);
      });
    }
    return true;
  }

  function bindEvents() {
    $('incubatorBoardToggleBtn')?.addEventListener?.('click', toggle);
    $('modelReviewToggleBtn')?.addEventListener?.('click', () => {
      if (state.open) close();
    });

    const page = $('incubatorBoardPage');
    if (page && page.addEventListener) {
      let composing = false;
      page.addEventListener('compositionstart', e => {
        if (e.target?.id === 'incSearchInput') composing = true;
      });
      page.addEventListener('compositionend', e => {
        if (e.target?.id === 'incSearchInput') {
          composing = false;
          state.filters.query = e.target.value || '';
          render();
        }
      });
      page.addEventListener('change', e => {
        const id = e.target?.id;
        if (id === 'incStrategyFilter') state.filters.strategy = e.target.value;
        else if (id === 'incKindFilter') state.filters.kind = e.target.value;
        else if (id === 'incDirectionFilter') state.filters.direction = e.target.value;
        else if (id === 'incTfFilter') state.filters.tf = e.target.value;
        else if (id === 'incWindowFilter') state.filters.windowDays = e.target.value;
        else return;
        render();
      });
      page.addEventListener('input', e => {
        if (e.target?.id !== 'incSearchInput') return;
        if (composing) return;
        state.filters.query = e.target.value || '';
        clearTimeout(searchTimer);
        searchTimer = setTimeout(() => {
          render();
          const input = $('incSearchInput');
          if (input && input.focus) {
            input.focus();
            const len = String(input.value || '').length;
            input.setSelectionRange?.(len, len);
          }
        }, 120);
      });
      page.addEventListener('click', e => {
        const target = e.target?.closest?.('button, tr[data-inc-idx]');
        if (!target) return;
        if (target.id === 'incCloseBtn') { close(); return; }
        if (target.id === 'incRefreshBtn') { void refresh(); return; }
        if (target.id === 'incViewMatrixBtn') { state.view = 'matrix'; render(); return; }
        if (target.id === 'incViewFeedBtn') { state.view = 'feed'; render(); return; }
        const idxAttr = target.getAttribute?.('data-inc-idx');
        if (idxAttr != null) {
          const sig = visibleSignals[Number(idxAttr)];
          if (sig) void jumpToSignal(sig);
        }
      });
    }

    root.document?.addEventListener?.('keydown', e => {
      if (e.key === 'Escape' && state.open) close();
    });
  }

  root.IncubatorBoardUI = {
    open,
    close,
    toggle,
    isOpen,
    refresh,
    render,
    jumpToSignal,
    state,
    _test: { filterSignals, buildMatrix },
  };

  if (typeof document !== 'undefined') {
    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', bindEvents);
    else bindEvents();
  }
})(typeof window === 'undefined' ? globalThis : window);
