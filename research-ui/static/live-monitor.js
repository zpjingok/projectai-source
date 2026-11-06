(function (root) {
  'use strict';

  let preferredBackend = 'v1';
  try {
    const stored = root.localStorage?.getItem('research-live-monitor-backend');
    if (['v1', 'v2'].includes(stored)) preferredBackend = stored;
  } catch (_) {}
  const state = {
    open: false,
    filter: 'all',
    positionTab: 'open',
    isExpanded: false,
    summary: null,
    activeSignalId: null,
    activeSignal: null,
    loadingSignalId: null,
    savingReview: false,
    backend:preferredBackend,epoch:0,summarySeq:0,page:1,error:null,csrfToken:null,committingSignal:false,
  };

  const $ = id => document.getElementById(id);
  const esc = v => String(v ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

  const backendV2=()=>state.backend==='v2';
  const engineName=s=>({double_resonance:'🌟 双引擎共振',e08_adaptive:'⚡ e08 自适应',aesthetic_sweet:'🏛 审美甜区'}[s?.engine_source]||'e08');
  async function api(path, options = {},forceV2=false,tokenOverride=null) {
    const epoch=state.epoch,v2=forceV2||backendV2();
    const url=v2?'http://127.0.0.1:8781'+path.replace('/api/live-monitor','/api/live-monitor-v2'):path;
    const controller=new AbortController(),timer=setTimeout(()=>controller.abort(),12000);
    try {
      const r=await fetch(url,{...options,signal:controller.signal,headers:{'Content-Type':'application/json',...(v2&&options.method?{'X-Live-Monitor-V2-Token':tokenOverride??state.csrfToken??''}:{}),...(options.headers||{})}});
      let body=null;try{body=await r.json();}catch(_){}
      if(epoch!==state.epoch)throw new Error('监控后端已切换；旧响应已忽略');
      if(!r.ok)throw new Error(String(r.status)+(body?.error?': '+body.error:''));
      return body;
    }finally{clearTimeout(timer);}
  }
  function mayLeave() {
    if(state.savingReview||state.committingSignal){toast('样本正在保存或载入，请稍候再切换。');return false;}
    return root.ResearchUI?.confirmLiveMonitorChange?.()!==false;
  }
  async function switchBackend(version) {
    if(!['v1','v2'].includes(version)||version===state.backend||!mayLeave())return false;
    state.epoch++;state.summarySeq++;state.backend=version;state.page=1;state.filter='all';state.summary=null;state.csrfToken=null;state.error=null;state.activeSignalId=null;state.activeSignal=null;state.loadingSignalId=null;
    root.ResearchUI?.clearLiveMonitorSelection?.();
    try{root.localStorage?.setItem('research-live-monitor-backend',version);}catch(_){}
    renderPanel();await refreshSummary();return true;
  }

  function toast(msg) {
    const el = $('toast');
    if (!el) return;
    el.textContent = msg;
    el.classList.add('show');
    clearTimeout(toast.timer);
    toast.timer = setTimeout(() => el.classList.remove('show'), 3200);
  }

  function formatDepthMode(mode) {
    if (mode === 'shallow_ma3_ma5') return '浅回踩 (MA3+MA5 同向拐头)';
    if (mode === 'deep_ma5_ma10') return '深回踩 (MA5+MA10 同向拐头)';
    if (mode === 'deep_ma20_hold' || mode === 'deep_hold_ma20_original_sync') return '深回踩守 MA20（不声明 MA5/10 同步）';
    return mode || '自适应均线联动';
  }

  function renderBadge() {
    const badge = $('liveMonitorBadge');
    const btn = $('liveMonitorToggleBtn');
    if (!badge || !btn) return;
    const counts = state.summary?.counts || {};
    const unreviewed = Number(counts.unreviewed_count || 0);
    const total = Number(counts.total_signals || 0);
    if (unreviewed > 0) {
      badge.hidden = false;
      badge.textContent = String(unreviewed);
      badge.className = 'live-monitor-badge has-unreviewed';
      btn.title = `有 ${unreviewed} 条实时信号待复盘（共 ${total} 条）`;
    } else if (total > 0) {
      badge.hidden = false;
      badge.textContent = String(total);
      badge.className = 'live-monitor-badge';
      btn.title = `共 ${total} 条实时信号（已全部复盘）`;
    } else {
      badge.hidden = true;
    }
  }

  function filteredSignals() {
    const signals = state.summary?.signals || [];
    if (state.filter === 'fractal') return signals.filter(s => s.signal_type === 'fractal_penetration');
    if (state.filter === 'tier1') return signals.filter(s => s.tier === 'tier1_action');
    if (state.filter === 'tier2') return signals.filter(s => s.tier === 'tier2_watch');
    if (state.filter === 'unreviewed') return signals.filter(s => !s.reviewed);
    if (['double_resonance','e08_adaptive','aesthetic_sweet'].includes(state.filter))return signals.filter(s=>s.engine_source===state.filter);
    return signals;
  }

  function renderBanner() {
    const banner = $('liveSignalBanner');
    if (!banner) return;
    const sig = state.activeSignal;
    if (!sig) {
      banner.hidden = true;
      banner.innerHTML = '';
      return;
    }
    banner.hidden = false;
    const isFractal = sig.signal_type === 'fractal_penetration';
    const isTier1 = sig.tier === 'tier1_action';
    const isLong = sig.direction === 'long';
    const tierBadge = isFractal
      ? `<span class="lm-tag lm-tier1">🔥 ${esc(sig.pair_role || '跨周期穿透')} · ${esc(sig.pair_name || '')}</span>`
      : isTier1
      ? '<span class="lm-tag lm-tier1">🔥 Tier 1 行动信号</span>'
      : '<span class="lm-tag lm-tier2">👀 Tier 2 形态观察</span>';
    const dirBadge = isLong
      ? '<span class="lm-tag lm-long">做多 LONG</span>'
      : '<span class="lm-tag lm-short">做空 SHORT</span>';
    const v2=backendV2();
    const diag=v2?`<span class="lm-tag">${esc(engineName(sig))}</span><span>审美 V5 ${Number.isFinite(sig.aesthetic_metrics?.v5_score)?sig.aesthetic_metrics.v5_score.toFixed(3):'—'} · HTF ${esc(sig.mtf_context?.htf_timeframe||'—')} ${sig.mtf_context?.htf_aligned?'同向':'未通过同向检查'}</span>`:'';
    const emPnl = Number(sig.exit_marker?.pnl_pct ?? (sig.exit_marker?.realized_return_pct != null ? sig.exit_marker.realized_return_pct * 100 : 0));
    const exitInfo = sig.exit_marker
      ? `<span class="lm-tag lm-exit">🏁 虚拟平仓：${esc(sig.exit_marker.exit_reason_cn || sig.exit_marker.exit_reason || '平仓')} (${emPnl > 0 ? '+' : ''}${emPnl.toFixed(2)}% · 持仓 ${sig.exit_marker.bars_held ?? sig.exit_marker.hold_bars ?? 0} 根)</span>`
      : '';
    const reviewStatus = sig.saved_sample_id
      ? `<span class="lm-tag lm-reviewed">✅ 已存入样本库 (${esc(sig.saved_sample_id)})</span>`
      : sig.reviewed
      ? '<span class="lm-tag lm-reviewed">✓ 已标记复盘</span>'
      : '<span class="lm-tag lm-pending">⏳ 待复盘确认</span>';

    const targetSid = state.summary?.target_strategy_id || 'STR-V2-0012';

    banner.innerHTML = `
      <div class="lm-banner-main">
        <div class="lm-banner-title">
          ${tierBadge} ${dirBadge} ${diag}
          <strong>${esc(sig.name || sig.symbol)} (${esc(sig.symbol)}) · ${esc(sig.timeframe)}</strong>
          <span>${v2?'信号柱入场参考（非模拟成交）':'信号柱'}：<code>${esc(sig.signal_dt)}</code> @ <strong>${esc(sig.entry_price)}</strong></span>
          ${exitInfo} ${reviewStatus}
        </div>
        <div class="lm-banner-sub">
          ${isFractal
            ? `<span><strong>跨周期穿透：</strong>${esc(sig.pair_role || '')} · 宏观 ${esc(sig.macro_tf || '')} 顺势 S 位 + 微观 ${esc(sig.micro_tf || '')} 拒止 | <strong>极窄结构止损：${esc(sig.sl_price || '')}</strong>（风险仅 ${esc(sig.risk_points || '')} 点）</span>`
            : `<span><strong>机器识别：</strong>${esc(formatDepthMode(sig.depth_mode))} + 趋势背景 MA${esc((sig.highlight_mas?.trend_backbone || [20, 35, 60]).join('/'))} · ${esc(sig.reason || '')}</span>`
          }
          <span class="lm-banner-tip">💡 均线高亮与入场点已载入右侧草稿；您可用右侧 <strong>趋势线笔(1) / S线笔(2) / 回调结束点(3) / 入场判断点</strong> 自由修改，再点击右侧按钮保存！</span>
        </div>
        ${v2?'<details><summary>双引擎、护栏与来源诊断</summary><pre style="max-height:220px;overflow:auto;white-space:pre-wrap">'+esc(JSON.stringify({aesthetic:sig.aesthetic_metrics,e08:sig.e08_metrics,mtf:sig.mtf_context,veto:sig.veto_reasons,dataset:sig.dataset_id,signal_confirmation_utc:sig.signal_close_time,htf_completed_utc:sig.mtf_context?.htf_close_time,source:sig.snapshot_provenance},null,2))+'</pre></details>':''}
      </div>
      <div class="lm-banner-actions">
        <button type="button" class="secondary-btn" data-lm-action="center">🎯 定位信号柱</button>
        <button type="button" class="primary-btn" data-lm-action="save-sample" ${state.savingReview || state.loadingSignalId ? 'disabled' : ''}>
          ${state.savingReview ? '正在保存…' : `💾 存入样本库 (${esc(targetSid)})`}
        </button>
        <button type="button" class="secondary-btn" data-lm-action="mark-reviewed" ${state.savingReview || state.loadingSignalId || sig.reviewed ? 'disabled' : ''}>
          ✓ 仅标已读
        </button>
        <button type="button" class="quiet-btn" data-lm-action="close-banner" title="快捷键：Esc">✕ 退出信号复盘 (Esc)</button>
      </div>
    `;
  }

  function v2HeartbeatLabel(hb) {
    const mode=String(hb.mode||''),live=mode==='live_tianqin_5m_daemon',replay=mode.startsWith('replay_local');
    const done=hb.completed_slots_count??hb.completed_slots??hb.slots_count??(Array.isArray(hb.slots)?hb.slots.length:0);
    const total=hb.expected_slots_count??hb.slots_count??'—';
    const status=({ok:'本轮已完成',running:'运行中',in_progress:'处理中',partial:'部分槽位异常',error:'监控异常',not_started:'尚未启动'})[hb.status]||'状态待确认';
    const run=live?'天勤实时 · 每5分钟 · 第'+(hb.cycle??'—')+'轮':replay?'本地回放':mode==='live_tianqin_once'?'天勤单次扫描':'V2 状态';
    let updated='尚无更新时间';
    if(hb.updated_at){const date=new Date(hb.updated_at);updated=Number.isFinite(date.getTime())?date.toLocaleString('zh-CN',{timeZone:'Asia/Shanghai',year:'numeric',month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',second:'2-digit',hour12:false}).replace(/\//g,'-')+'（北京时间）':'更新时间无法解析';}
    return run+' · '+done+'/'+total+'槽 · '+status+' · 更新 '+updated;
  }

  function renderPanel() {
    renderBadge();
    renderBanner();
    const panel = $('liveMonitorPanel');
    const btn = $('liveMonitorToggleBtn');
    if (!panel) return;
    panel.hidden = !state.open;
    if (btn) {
      btn.setAttribute('aria-expanded', String(state.open));
      btn.classList.toggle('active', state.open);
    }
    if (!state.open) return;

    const existingGrid = panel.querySelector('.lm-signal-grid');
    const existingTable = panel.querySelector('.lm-pos-table-wrap');
    const savedGridScroll = existingGrid ? existingGrid.scrollTop : 0;
    const savedTableScroll = existingTable ? existingTable.scrollTop : 0;

    const hb = state.summary?.heartbeat || {};
    const counts = state.summary?.counts || {};
    const openPositions = state.summary?.open_positions || [];
    const closedPositions = state.summary?.closed_positions || [];
    const pendingPositions=state.summary?.pending_positions||[];

    const hbStatusMap = {
      running: '🟢 实时监控运行中',
      completed: '🔵 本地回放/单次扫描已就绪',
      error: '🔴 监控异常',
      not_started: '⚪ 尚未启动',
    };
    const hbText = hbStatusMap[hb.status] || hb.status || '未知';
    const lastTime = hb.updated_at ? hb.updated_at.replace('T', ' ').slice(0, 19) : '—';

    const items = filteredSignals();
    let listHtml = '';
    if (state.filter === 'positions') {
      const openRowsHtml = openPositions.map(p => {
        const unPnl = Number(p.unrealized_pnl_pct ?? (p.unrealized_return_pct != null ? p.unrealized_return_pct * 100 : 0));
        const entryDt = (p.entry_dt || p.signal_source_time || '').replace('T', ' ').slice(5, 16);
        const lastPrice = p.last_price ?? p.current_price ?? p.entry_price;
        const barsHeld = p.bars_held ?? p.hold_bars ?? 0;
        const dirLabel = p.direction === 'long' ? '做多' : '做空';
        const active = p.signal_id === state.activeSignalId ? ' class="active"' : '';
        return `
          <tr${active}>
            <td><span class="lm-tag ${p.direction === 'long' ? 'lm-long' : 'lm-short'}">${dirLabel}</span></td>
            <td><strong>${esc(p.name || p.symbol)}</strong> <code class="lm-code">${esc(p.symbol)}</code></td>
            <td><code>${esc(p.timeframe)}</code></td>
            <td>${esc(entryDt)}</td>
            <td>${esc(p.entry_price)}</td>
            <td><strong>${esc(lastPrice)}</strong></td>
            <td><strong class="${unPnl >= 0 ? 'up' : 'down'}">${unPnl >= 0 ? '+' : ''}${unPnl.toFixed(2)}%</strong></td>
            <td>${barsHeld} 根</td>
            <td>${esc(p.active_stop_price ?? p.sl_price ?? '—')}</td>
            <td><span class="lm-role-pill">${esc(p.pair_role || '—')}</span></td>
            <td>${p.signal_id ? `<button type="button" class="secondary-btn lm-btn-sm" data-lm-open="${esc(p.signal_id)}">看图 →</button>` : '—'}</td>
          </tr>
        `;
      }).join('') || '<tr><td colspan="11" class="empty-copy">当前无未平仓虚拟持仓</td></tr>';

      const closedRowsHtml = closedPositions.map(p => {
        const pnl = Number(p.pnl_pct ?? (p.realized_return_pct != null ? p.realized_return_pct * 100 : 0));
        const entryDt = (p.entry_dt || p.signal_source_time || '').replace('T', ' ').slice(5, 16);
        const exitDt = (p.exit_dt || p.exit_source_time || '').replace('T', ' ').slice(5, 16);
        const barsHeld = p.bars_held ?? p.hold_bars ?? 0;
        const exitReason = p.exit_reason_cn || p.exit_reason || '已平仓';
        const active = p.signal_id === state.activeSignalId ? ' class="active"' : '';
        return `
          <tr${active}>
            <td><span class="lm-tag ${p.direction === 'long' ? 'lm-long' : 'lm-short'}">${p.direction === 'long' ? '多' : '空'}</span></td>
            <td><strong>${esc(p.name || p.symbol)}</strong> <code class="lm-code">${esc(p.symbol)}</code></td>
            <td><code>${esc(p.timeframe)}</code></td>
            <td>${esc(entryDt)}</td>
            <td>${esc(exitDt)}</td>
            <td>${esc(p.entry_price)}</td>
            <td><strong>${esc(p.exit_price)}</strong></td>
            <td><strong class="${pnl >= 0 ? 'up' : 'down'}">${pnl >= 0 ? '+' : ''}${pnl.toFixed(2)}%</strong></td>
            <td>${barsHeld} 根</td>
            <td><span class="lm-tag lm-exit">${esc(exitReason)}</span></td>
            <td>${p.signal_id ? `<button type="button" class="secondary-btn lm-btn-sm" data-lm-open="${esc(p.signal_id)}">看图 →</button>` : '—'}</td>
          </tr>
        `;
      }).join('') || '<tr><td colspan="11" class="empty-copy">暂无虚拟平仓记录</td></tr>';

      const pendingRowsHtml = pendingPositions.map(p => `
        <tr>
          <td><span class="lm-tag ${p.direction === 'long' ? 'lm-long' : 'lm-short'}">${p.direction === 'long' ? '多' : '空'}</span></td>
          <td><strong>${esc(p.name || p.symbol)}</strong> <code>${esc(p.symbol)}</code></td>
          <td><code>${esc(p.timeframe)}</code></td>
          <td colspan="8">待下一柱开盘成交${p.data_gap_review_required ? '；数据缺口待复核' : ''}</td>
        </tr>
      `).join('') || '<tr><td colspan="11" class="empty-copy">暂无待成交委托</td></tr>';

      listHtml = `
        <div class="lm-pos-table-wrap">
          <div class="lm-pos-subtabs">
            <button type="button" class="lm-subtab-btn ${state.positionTab === 'open' ? 'active' : ''}" data-lm-subtab="open">当前持仓 (${openPositions.length})</button>
            <button type="button" class="lm-subtab-btn ${state.positionTab === 'closed' ? 'active' : ''}" data-lm-subtab="closed">历史平仓 (${closedPositions.length})</button>
            ${pendingPositions.length ? `<button type="button" class="lm-subtab-btn ${state.positionTab === 'pending' ? 'active' : ''}" data-lm-subtab="pending">待成交 (${pendingPositions.length})</button>` : ''}
          </div>
          ${state.positionTab === 'open' ? `
            <table class="lm-pos-table">
              <thead>
                <tr>
                  <th>方向</th>
                  <th>标的</th>
                  <th>周期</th>
                  <th>入场时间</th>
                  <th>开仓价</th>
                  <th>最新价</th>
                  <th>浮动盈亏</th>
                  <th>持仓K线</th>
                  <th>动态止损</th>
                  <th>穿透角色</th>
                  <th>图表</th>
                </tr>
              </thead>
              <tbody>${openRowsHtml}</tbody>
            </table>
          ` : state.positionTab === 'closed' ? `
            <table class="lm-pos-table">
              <thead>
                <tr>
                  <th>方向</th>
                  <th>标的</th>
                  <th>周期</th>
                  <th>入场时间</th>
                  <th>平仓时间</th>
                  <th>开仓价</th>
                  <th>平仓价</th>
                  <th>实现盈亏</th>
                  <th>持仓K线</th>
                  <th>平仓原因</th>
                  <th>图表</th>
                </tr>
              </thead>
              <tbody>${closedRowsHtml}</tbody>
            </table>
          ` : `
            <table class="lm-pos-table">
              <thead>
                <tr><th>方向</th><th>标的</th><th>周期</th><th colspan="8">状态说明</th></tr>
              </thead>
              <tbody>${pendingRowsHtml}</tbody>
            </table>
          `}
        </div>
      `;
    } else {
      const visible=backendV2()?items:items.slice((state.page-1)*40,state.page*40);
      listHtml = visible.map(s => {
        const active = s.signal_id === state.activeSignalId ? ' active' : '';
        const loading = s.signal_id === state.loadingSignalId ? ' loading' : '';
        const isFractal = s.signal_type === 'fractal_penetration';
        const isTier1 = s.tier === 'tier1_action';
        const isLong = s.direction === 'long';
        const tierChip = isFractal
          ? `<span class="lm-tag lm-tier1">🔥 ${esc(s.pair_role || s.pair_name || '穿透')}</span>`
          : isTier1
          ? '<span class="lm-tag lm-tier1">🔥 Tier 1 触发</span>'
          : '<span class="lm-tag lm-tier2">👀 Tier 2 观察</span>';
        const dirChip = isLong
          ? '<span class="lm-tag lm-long">做多</span>'
          : '<span class="lm-tag lm-short">做空</span>';
        const reviewChip = s.saved_sample_id
          ? `<span class="lm-tag lm-reviewed">✅ 已存 ${esc(s.saved_sample_id)}</span>`
          : s.reviewed
          ? '<span class="lm-tag lm-reviewed">✓ 已复盘</span>'
          : '<span class="lm-tag lm-pending">待复盘</span>';
        const emPnl = s.exit_marker ? Number(s.exit_marker.pnl_pct ?? (s.exit_marker.realized_return_pct != null ? s.exit_marker.realized_return_pct * 100 : 0)) : 0;
        const exitChip = s.exit_marker
          ? `<span class="lm-tag lm-exit">平仓 ${emPnl > 0 ? '+' : ''}${emPnl.toFixed(2)}%</span>`
          : '';
        const tipText = `${s.name || s.symbol} · ${s.timeframe} · 入场: ${s.entry_price} · ${isFractal ? `${s.pair_name || ''} 止损@${s.sl_price || ''}` : formatDepthMode(s.depth_mode)}`;
        return `
          <button type="button" class="lm-signal-card${active}${loading}" data-lm-open="${esc(s.signal_id)}" title="${esc(tipText)}">
            <div class="lm-card-top">
              <div class="lm-card-badges">${tierChip} ${dirChip} ${exitChip} ${backendV2()?`<span class="lm-tag">${esc(engineName(s))}</span>`:''}</div>
              ${reviewChip}
            </div>
            <div class="lm-card-title">
              <strong>${esc(s.name || s.symbol)}</strong>
              <code>${esc(s.symbol)} · ${esc(s.timeframe)}</code>
            </div>
            <div class="lm-card-meta">
              <span>🕒 ${esc(s.signal_dt)}</span>
              <span>入场 <strong>${esc(s.entry_price)}</strong></span>
            </div>
          </button>
        `;
      }).join('') || '<div class="empty-copy">当前筛选下没有实时信号记录。</div>';
    }

    panel.className = 'live-monitor-panel' + (state.isExpanded ? ' is-expanded' : '');
    panel.innerHTML = `
      <div class="lm-head">
        <div class="lm-head-left">
          <strong>📡 实时监控信号复盘台 · ${backendV2()?'V2 双引擎':'V1 e08'}</strong>
          <span><button type="button" class="secondary-btn" data-lm-backend="v2" ${state.savingReview?'disabled':''}>${backendV2()?'● ':''}V2 双引擎</button> <button type="button" class="secondary-btn" data-lm-backend="v1" ${state.savingReview?'disabled':''}>${!backendV2()?'● ':''}V1 原监控</button></span>
          ${state.error?'<span role="alert">'+esc(state.error)+'；可使用上方按钮切换后端。</span>':''}
          <span class="lm-hb-status">${backendV2()?esc(v2HeartbeatLabel(hb)):`${hbText} · 最近更新 ${esc(lastTime)} · 监控 ${hb.slots_monitored || 27} 个周期槽位`}</span>
        </div>
        <div class="lm-head-right">
          <div class="lm-filters" role="tablist">
            ${backendV2()?['double_resonance','e08_adaptive','aesthetic_sweet'].map(k=>`<button type="button" class="lm-filter-btn ${state.filter===k?'active':''}" data-lm-filter="${k}">${esc(engineName({engine_source:k}))} (${counts[k]||0})</button>`).join(''):''}
            <button type="button" class="lm-filter-btn ${state.filter === 'all' ? 'active' : ''}" data-lm-filter="all">全部 (${counts.total_signals || 0})</button>
            <button type="button" class="lm-filter-btn ${state.filter === 'fractal' ? 'active' : ''}" data-lm-filter="fractal">🔥 跨周期穿透 (${counts.fractal_count || 0})</button>
            <button type="button" class="lm-filter-btn ${state.filter === 'tier1' ? 'active' : ''}" data-lm-filter="tier1">🔥 Tier 1 触发 (${counts.tier1_count || 0})</button>
            <button type="button" class="lm-filter-btn ${state.filter === 'tier2' ? 'active' : ''}" data-lm-filter="tier2">👀 Tier 2 观察 (${counts.tier2_count || 0})</button>
            <button type="button" class="lm-filter-btn ${state.filter === 'unreviewed' ? 'active' : ''}" data-lm-filter="unreviewed">⏳ 待复盘 (${counts.unreviewed_count || 0})</button>
            <button type="button" class="lm-filter-btn ${state.filter === 'positions' ? 'active' : ''}" data-lm-filter="positions">📊 虚拟持仓 (${openPositions.length}持 / ${counts.closed_positions_count??closedPositions.length}平)</button>
          </div>
          <button type="button" class="secondary-btn" data-lm-action="toggle-expand">${state.isExpanded ? '⤓ 默认高度' : '⤢ 放大看板'}</button>
          <button type="button" class="secondary-btn" data-lm-action="refresh">↻ 刷新清单</button>
          <button type="button" class="quiet-btn" data-lm-action="collapse">收起 ▲</button>
        </div>
      </div>
      <div class="lm-pagination">第 ${state.summary?.pagination?.page||state.page} / ${state.summary?.pagination?.pages||Math.max(1,Math.ceil(items.length/40))} 页 · 每页最多 40 条
        <button type="button" data-lm-page="-1" ${state.page<=1?'disabled':''}>上一页</button>
        <button type="button" data-lm-page="1" ${state.page>=(state.summary?.pagination?.pages||Math.max(1,Math.ceil(items.length/40)))?'disabled':''}>下一页</button>
      </div>
      ${state.filter === 'positions' ? listHtml : `<div class="lm-signal-grid">${listHtml}</div>`}
    `;

    const newGrid = panel.querySelector('.lm-signal-grid');
    if (newGrid && savedGridScroll > 0) newGrid.scrollTop = savedGridScroll;
    const newTable = panel.querySelector('.lm-pos-table-wrap');
    if (newTable && savedTableScroll > 0) newTable.scrollTop = savedTableScroll;
  }

  function updateActiveVisuals(signalId, isLoading) {
    if (!panel) return;
    panel.querySelectorAll('.lm-signal-card').forEach(card => {
      const match = card.getAttribute('data-lm-open') === signalId;
      card.classList.toggle('active', match && !isLoading);
      card.classList.toggle('loading', match && isLoading);
    });
    panel.querySelectorAll('.lm-pos-table tr').forEach(tr => {
      const match = tr.getAttribute('data-lm-open') === signalId;
      tr.classList.toggle('active', match);
    });
  }
  }

  async function refreshSummary({silent=false}={}) {
    const epoch=state.epoch,seq=++state.summarySeq;
    try{
      const query=backendV2()?`?page=${state.page}&page_size=40&filter=${encodeURIComponent(state.filter)}`:'';
      const data=await api('/api/live-monitor/summary'+query);
      if(epoch!==state.epoch||seq!==state.summarySeq)return null;
      state.summary=data;state.csrfToken=data.csrf_token||null;state.error=null;
      if(data.pagination)state.page=data.pagination.page;
      if(state.activeSignalId){const updated=(data.signals||[]).find(s=>s.signal_id===state.activeSignalId);if(updated)state.activeSignal={...state.activeSignal,...updated,aesthetic_metrics:{...state.activeSignal?.aesthetic_metrics,...updated.aesthetic_metrics}};}
      renderPanel();return data;
    }catch(err){
      if(epoch!==state.epoch||seq!==state.summarySeq)return null;
      state.summary=null;state.error=(backendV2()?'V2':'V1')+' 离线或读取失败：'+err.message;
      renderPanel();if(!silent)toast(state.error);return null;
    }
  }

  async function openLiveSignal(signalId) {
    if(!signalId||state.savingReview||!mayLeave())return false;
    const epoch=state.epoch,stamp=root.ResearchUI?.liveMonitorContext?.().stamp;
    state.loadingSignalId=signalId;
    updateActiveVisuals(signalId, true);
    try{
      const detail=await api('/api/live-monitor/signals/'+encodeURIComponent(signalId));
      if(epoch!==state.epoch||state.loadingSignalId!==signalId)return false;
      if(detail.signal?.signal_id!==signalId)throw new Error('信号身份不匹配');
      const context=root.ResearchUI?.liveMonitorContext?.();
      if(context?.busy||stamp!==context?.stamp)throw new Error('读取期间草稿或工作区发生变化；当前修改已保留');
      const target=state.summary?.target_strategy_id||'STR-V2-0012';
      state.committingSignal=true;
      if(root.ResearchUI?.loadLiveSignalSnapshot&&await root.ResearchUI.loadLiveSignalSnapshot(detail.signal,detail.dataset,detail.enriched_draft,target)===false)return false;
      if(epoch!==state.epoch)return false;
      state.activeSignalId=signalId;state.activeSignal=detail.signal;
      renderBanner();
      updateActiveVisuals(signalId, false);
      toast('已载入 '+(backendV2()?'V2':'V1')+' 冻结信号；入场标记仅为研究参考');return true;
    }catch(err){if(epoch===state.epoch)toast('载入实时信号失败：'+err.message);return false;}
    finally{state.committingSignal=false;if(epoch===state.epoch&&state.loadingSignalId===signalId){state.loadingSignalId=null;updateActiveVisuals(state.activeSignalId, false);}}
  }

  async function updateSavedV2Sample(samplePayload,sid,sampleId,revision,options={}) {
    const context=root.ResearchUI?.liveMonitorContext?.();
    if(state.savingReview||state.loadingSignalId||context?.busy||context?.strategyId!==sid||context?.editingId!==sampleId||context?.datasetId!==samplePayload.dataset_id){toast('已存样本编辑身份或状态已变化，未发送请求');return false;}
    const epoch=state.epoch,stamp=context.stamp;
    if(root.ResearchUI?.beginLiveMonitorSave?.()===false)return false;
    state.savingReview=true;renderPanel();
    try{
      const access=await api('/api/live-monitor/summary',{},true);
      const body={sample:samplePayload,expected_revision:revision};
      const reason=$('correctionReason')?.value?.trim(),source=$('correctionSource')?.value?.trim();
      if(reason||source)body.correction={reason:reason||'',source:source||''};
      const result=await api('/api/live-monitor/strategies/'+encodeURIComponent(sid)+'/samples/'+encodeURIComponent(sampleId)+'/update-reviewed-sample',{method:'POST',body:JSON.stringify(body)},true,access.csrf_token);
      if(epoch!==state.epoch)return false;
      if(stamp===root.ResearchUI?.liveMonitorContext?.().stamp)root.ResearchUI?.liveMonitorSampleSaved?.(result.sample,result.strategy);
      if(typeof options.onSaved==='function')options.onSaved(result.sample);
      toast((result.already_exists?'内容相同，保留原版本：':'已更新V2样本：')+sampleId+' · revision '+result.sample.revision);return true;
    }catch(err){toast('V2样本更新失败，草稿和原版本已保留：'+err.message);return false;}
    finally{root.ResearchUI?.endLiveMonitorSave?.();state.savingReview=false;renderPanel();}
  }

  async function saveReviewedSample() {
    const sig=state.activeSignal,context=root.ResearchUI?.liveMonitorContext?.();
    if(context?.editingId&&String(context.datasetId||'').startsWith('live_snapshot_v2:'))return updateSavedV2Sample(root.ResearchUI.serializePayload(),context.strategyId,context.editingId,context.revision);
    if(!sig||state.activeSignalId!==sig.signal_id||state.savingReview||state.loadingSignalId||context?.busy)return false;
    if(backendV2()&&context?.datasetId!==sig.dataset_id){toast('当前草稿不是所选 V2 冻结行情，未保存');return false;}
    if(!root.ResearchUI?.serializePayload)return false;
    const epoch=state.epoch,signalId=sig.signal_id,samplePayload=root.ResearchUI.serializePayload();
    const stamp=root.ResearchUI?.liveMonitorContext?.().stamp;
    if(backendV2())samplePayload.outcome='pending';
    if(backendV2()&&root.ResearchUI?.beginLiveMonitorSave?.()===false)return false;
    state.savingReview=true;renderPanel();
    try{
      const res=await api('/api/live-monitor/signals/'+encodeURIComponent(signalId)+'/save-reviewed-sample',{method:'POST',body:JSON.stringify({strategy_id:state.summary?.target_strategy_id||'STR-V2-0012',sample:samplePayload})});
      if(epoch!==state.epoch||state.activeSignalId!==signalId)return false;
      state.activeSignal=res.signal||sig;
      if(backendV2()){if(stamp===root.ResearchUI?.liveMonitorContext?.().stamp)root.ResearchUI?.liveMonitorSampleSaved?.(res.sample,res.strategy);}
      else if(root.ResearchUI?.selectStrategy&&res.strategy?.id){await root.ResearchUI.selectStrategy(res.strategy.id,{internal:true});if(root.ResearchUI?.loadLiveSignalSnapshot){const d=await api('/api/live-monitor/signals/'+encodeURIComponent(signalId));await root.ResearchUI.loadLiveSignalSnapshot(d.signal,d.dataset,samplePayload,res.strategy.id);}}
      await refreshSummary({silent:true});
      toast((res.already_exists?'已返回同一份样本：':'已保存待评价样本：')+(res.sample?.id||''));return true;
    }catch(err){if(epoch===state.epoch)toast('保存失败，草稿已保留：'+err.message);return false;}
    finally{if(backendV2())root.ResearchUI?.endLiveMonitorSave?.();state.savingReview=false;renderPanel();}
  }

  async function markSignalReviewed() {
    const sig = state.activeSignal;
    if (!sig || state.savingReview || state.loadingSignalId || root.ResearchUI?.liveMonitorContext?.().busy) return false;
    const epoch=state.epoch;
    state.savingReview = true;
    renderBanner();
    try {
      const res = await api('/api/live-monitor/signals/' + encodeURIComponent(sig.signal_id) + '/mark-reviewed', {
        method: 'POST',
        body: JSON.stringify({ reviewed: true }),
      });
      if(epoch!==state.epoch||state.activeSignalId!==sig.signal_id)return false;
      state.activeSignal = res.signal;
      await refreshSummary({ silent: true });
      toast('✓ 已将该信号标记为已复盘');
      return true;
    } catch (err) {
      toast('标记失败：' + err.message);
      return false;
    } finally {
      state.savingReview = false;
      renderPanel();
    }
  }

  function closeBanner() {
    if(!mayLeave())return false;
    state.epoch++;state.loadingSignalId=null;
    state.activeSignalId = null;
    state.activeSignal = null;
    root.ResearchUI?.clearLiveMonitorSelection?.();
    renderPanel();
  }

  function bindEvents() {
    const toggleBtn = $('liveMonitorToggleBtn');
    toggleBtn?.addEventListener('click', () => {
      state.open = !state.open;
      if (state.open) void refreshSummary({ silent: true });
      renderPanel();
    });

    const panel = $('liveMonitorPanel');
    panel?.addEventListener('click', e => {
      const backendBtn=e.target.closest('[data-lm-backend]');if(backendBtn){void switchBackend(backendBtn.dataset.lmBackend);return;}
      const pageBtn=e.target.closest('[data-lm-page]');if(pageBtn){state.page=Math.max(1,state.page+Number(pageBtn.dataset.lmPage));if(backendV2())void refreshSummary();else renderPanel();return;}
      const subtabBtn = e.target.closest('[data-lm-subtab]');
      if (subtabBtn) {
        state.positionTab = subtabBtn.dataset.lmSubtab;
        renderPanel();
        return;
      }
      const filterBtn = e.target.closest('[data-lm-filter]');
      if (filterBtn) {
        state.filter = filterBtn.dataset.lmFilter;state.page=1;
        if(backendV2())void refreshSummary();else renderPanel();
        return;
      }
      const actionBtn = e.target.closest('[data-lm-action]');
      if (actionBtn) {
        const act = actionBtn.dataset.lmAction;
        if (act === 'refresh') void refreshSummary();
        else if (act === 'collapse') {
          state.open = false;
          renderPanel();
        } else if (act === 'toggle-expand') {
          state.isExpanded = !state.isExpanded;
          renderPanel();
        }
        return;
      }
      const card = e.target.closest('[data-lm-open]');
      if (card) {
        void openLiveSignal(card.dataset.lmOpen);
      }
    });

    const banner = $('liveSignalBanner');
    banner?.addEventListener('click', e => {
      const actionBtn = e.target.closest('[data-lm-action]');
      if (!actionBtn) return;
      const act = actionBtn.dataset.lmAction;
      if (act === 'center' && state.activeSignal?.signal_time != null) {
        root.ResearchUI?.jumpChartToTime?.(state.activeSignal.signal_time);
      } else if (act === 'save-sample') {
        void saveReviewedSample();
      } else if (act === 'mark-reviewed') {
        void markSignalReviewed();
      } else if (act === 'close-banner') {
        closeBanner();
      }
    });
  }

  root.LiveMonitorUI = {
    refreshSummary,
    switchBackend,
    updateSavedV2Sample,
    isBusy:()=>state.savingReview||Boolean(state.loadingSignalId),
    saveCurrentV2(datasetId){if(!backendV2()||state.activeSignal?.dataset_id!==datasetId){toast('请在 V2 面板重新载入此信号，再保存冻结样本');return false;}return saveReviewedSample();},
    openLiveSignal,
    saveReviewedSample,
    markSignalReviewed,
    onSignalClosed() {
      state.epoch++;state.loadingSignalId=null;
      state.activeSignalId = null;
      state.activeSignal = null;
      renderPanel();
    },
  };

  // One load at startup fills the badge; after that the list is only re-fetched
  // while the panel is open (opening it also refreshes at once).
  const SUMMARY_POLL_MS = 5 * 60 * 1000;
  function start() {
    bindEvents();
    void refreshSummary({ silent: true });
    setInterval(() => { if (state.open) void refreshSummary({ silent: true }); }, SUMMARY_POLL_MS);
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start);
  else start();
})(typeof window === 'undefined' ? globalThis : window);
