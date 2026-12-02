/* Unified one-click triage staging pool UI for incubator & shadow signals. */
(function (root) {
  'use strict';

  const API_BASE = '/api/triage-pool';
  const ISSUE_OPTS = [
    ['false_entry', '假入场'],
    ['early_exit', '离场早'],
    ['late_exit', '离场晚'],
    ['bad_stop', '止损异常'],
    ['missed_good', '漏单好样本'],
    ['suspected_bug', '疑似Bug'],
  ];
  const ISSUE_LABEL = Object.fromEntries(ISSUE_OPTS.concat([['other', '其他']]));

  const state = {
    pool: { items: [], total: 0, pending_total: 0, counts_by_issue: {}, counts_by_family: {}, cluster_ready_threshold: 10 },
    activePreviewCard: null,
    modalOpen: false,
    drawerOpen: false,
  };

  const esc = v => String(v ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

  function injectStyles() {
    if (document.getElementById('triagePoolStyles')) return;
    const style = document.createElement('style');
    style.id = 'triagePoolStyles';
    style.textContent = `
      .tp-topbar-btn{margin-left:6px;padding:3px 9px;border-radius:6px;border:1px solid rgba(99,102,241,.45);background:rgba(99,102,241,.14);color:#c7d2fe;font-size:12px;cursor:pointer;display:inline-flex;align-items:center;gap:4px;white-space:nowrap}
      .tp-topbar-btn:hover{background:rgba(99,102,241,.28)}
      .tp-topbar-badge{background:#6366f1;color:#fff;border-radius:999px;padding:0 6px;font-size:11px;font-weight:600}
      .tp-float-bar{position:fixed;right:20px;bottom:20px;z-index:9200;display:flex;align-items:center;gap:8px;padding:8px 12px;border-radius:10px;background:rgba(15,23,42,.95);border:1px solid rgba(99,102,241,.55);color:#e2e8f0;font-size:12px;box-shadow:0 8px 24px rgba(0,0,0,.45)}
      .tp-btn-stage{padding:4px 10px;border-radius:6px;border:1px solid rgba(99,102,241,.65);background:#4f46e5;color:#fff;font-size:12px;cursor:pointer;font-weight:600}
      .tp-btn-stage:hover{background:#4338ca}
      .tp-btn-mini{padding:2px 7px;border-radius:5px;border:1px solid rgba(148,163,184,.35);background:rgba(30,41,59,.85);color:#cbd5e1;font-size:11px;cursor:pointer}
      .tp-btn-mini:hover{border-color:#818cf8;color:#fff}
      .tp-backdrop{position:fixed;inset:0;z-index:9500;background:rgba(2,6,23,.65);display:flex;align-items:center;justify-content:center}
      .tp-dialog{width:min(520px,92vw);max-height:85vh;overflow:auto;background:#0f172a;border:1px solid rgba(148,163,184,.3);border-radius:12px;padding:16px;color:#e2e8f0;box-shadow:0 16px 40px rgba(0,0,0,.6);font-size:13px}
      .tp-dialog-wide{width:min(760px,94vw)}
      .tp-dialog h3{margin:0 0 10px;font-size:15px;display:flex;align-items:center;justify-content:space-between}
      .tp-meta{background:rgba(30,41,59,.7);border-radius:8px;padding:8px 10px;margin-bottom:10px;font-size:12px;color:#cbd5e1;line-height:1.5}
      .tp-pills{display:flex;flex-wrap:wrap;gap:6px;margin-bottom:10px}
      .tp-pill{padding:5px 10px;border-radius:999px;border:1px solid rgba(148,163,184,.35);background:rgba(30,41,59,.7);color:#cbd5e1;cursor:pointer;font-size:12px}
      .tp-pill.sel{background:#4f46e5;border-color:#818cf8;color:#fff;font-weight:600}
      .tp-input{width:100%;box-sizing:border-box;padding:7px 9px;border-radius:6px;border:1px solid rgba(148,163,184,.35);background:#1e293b;color:#f8fafc;font-size:12px;margin-bottom:10px}
      .tp-actions{display:flex;justify-content:flex-end;gap:8px;margin-top:8px}
      .tp-list{display:flex;flex-direction:column;gap:6px;max-height:48vh;overflow:auto;margin:10px 0}
      .tp-row{display:flex;align-items:flex-start;justify-content:space-between;gap:10px;padding:8px 10px;border-radius:8px;background:rgba(30,41,59,.65);border:1px solid rgba(148,163,184,.18);font-size:12px}
      .tp-tag{display:inline-block;padding:1px 6px;border-radius:4px;background:rgba(99,102,241,.22);color:#c7d2fe;font-size:11px;margin-right:4px}
      .tp-tag-ready{background:rgba(16,185,129,.22);color:#6ee7b7}
      .tp-toast{position:fixed;top:16px;right:20px;z-index:9900;padding:8px 14px;border-radius:8px;background:#1e293b;border:1px solid #6366f1;color:#f8fafc;font-size:12px;box-shadow:0 6px 20px rgba(0,0,0,.4)}
    `;
    document.head.appendChild(style);
  }

  function toast(msg) {
    const el = document.createElement('div');
    el.className = 'tp-toast';
    el.textContent = msg;
    document.body.appendChild(el);
    setTimeout(() => el.remove(), 2600);
  }

  async function api(url, opts) {
    const r = await fetch(url, opts);
    const data = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(data.error || `HTTP ${r.status}`);
    return data;
  }

  async function refresh() {
    try {
      state.pool = await api(API_BASE);
      updateBadge();
    } catch (_) {}
  }

  function updateBadge() {
    const badge = document.getElementById('tpTopbarBadge');
    if (badge) badge.textContent = String(state.pool.pending_total ?? state.pool.total ?? 0);
  }

  function ensureTopbarButton() {
    if (document.getElementById('tpTopbarBtn')) return;
    const host = document.getElementById('topbarIncubatorPicker')?.parentElement
      || document.querySelector('.topbar-actions')
      || document.querySelector('header');
    if (!host) return;
    const btn = document.createElement('button');
    btn.id = 'tpTopbarBtn';
    btn.type = 'button';
    btn.className = 'tp-topbar-btn';
    btn.title = '查看统一暂存收件池（quant_lib/diagnostics/triage_samples_pool.json）';
    btn.innerHTML = '📥 暂存池 <span id="tpTopbarBadge" class="tp-topbar-badge">0</span>';
    btn.addEventListener('click', openDrawer);
    host.appendChild(btn);
    updateBadge();
  }

  function setPreviewCard(card) {
    state.activePreviewCard = card || null;
    renderFloatBar();
  }

  function renderFloatBar() {
    let bar = document.getElementById('tpFloatBar');
    const c = state.activePreviewCard;
    if (!c) {
      if (bar) bar.remove();
      return;
    }
    if (!bar) {
      bar = document.createElement('div');
      bar.id = 'tpFloatBar';
      bar.className = 'tp-float-bar';
      document.body.appendChild(bar);
    }
    const ev = c.event || {};
    const strat = (c.strategy_id || (Array.isArray(c.strategies) ? c.strategies[0] : '') || '').replace(/^[🧪⚠️🧭]\s*/, '');
    const sym = ev.symbol || c.symbol || '';
    const tf = ev.micro_tf || c.micro_tf || '';
    const dir = (ev.direction || c.direction || '') === 'short' ? '空' : '多';
    bar.innerHTML = `
      <span><b>${esc(strat || '信号')}</b> · ${esc(sym)} ${esc(tf)} ${dir}</span>
      <button type="button" class="tp-btn-stage" data-tp-float-stage>📥 一键暂存</button>
      <button type="button" class="tp-btn-mini" data-tp-float-close title="关闭浮条">✕</button>
    `;
    bar.querySelector('[data-tp-float-stage]')?.addEventListener('click', () => {
      openQuickStage({
        source: c._triage_source || 'incubator',
        strategy_id: strat,
        ref_id: c.card_id || c.id || '',
        symbol: sym,
        timeframe: tf,
        direction: ev.direction || c.direction || '',
        signal_time: String(ev.signal_time || c.signal_time || ''),
        trigger_dt: ev.trigger_dt || c.trigger_dt || '',
        net_r: typeof c.model?.R === 'number' ? c.model.R : (typeof c.result?.ret_r === 'number' ? c.result.ret_r : null),
      });
    });
    bar.querySelector('[data-tp-float-close]')?.addEventListener('click', () => setPreviewCard(null));
  }

  function openQuickStage(prefill) {
    const existing = document.getElementById('tpModalBackdrop');
    if (existing) existing.remove();
    const p = prefill || {};
    let selectedIssue = p.issue_type || 'false_entry';

    const wrap = document.createElement('div');
    wrap.id = 'tpModalBackdrop';
    wrap.className = 'tp-backdrop';
    wrap.innerHTML = `
      <div class="tp-dialog" role="dialog" aria-label="暂存到待研样本池">
        <h3><span>📥 暂存到统一收件池</span><button type="button" class="tp-btn-mini" data-tp-close>✕</button></h3>
        <div class="tp-meta">
          <div><b>来源</b>：${esc(p.source || 'manual')} &nbsp;|&nbsp; <b>策略</b>：${esc(p.strategy_id || '—')}</div>
          <div><b>标的</b>：${esc(p.symbol || '—')} · ${esc(p.timeframe || '—')} · ${esc(p.direction || '—')} &nbsp;|&nbsp; <b>时间</b>：${esc(p.trigger_dt || p.signal_time || '—')}</div>
          ${p.net_r != null ? `<div><b>模拟净R</b>：${Number(p.net_r).toFixed(2)}R</div>` : ''}
        </div>
        <div class="tp-pills">
          ${ISSUE_OPTS.map(([k, lbl]) => `<button type="button" class="tp-pill ${k === selectedIssue ? 'sel' : ''}" data-tp-issue="${k}">${lbl}</button>`).join('')}
        </div>
        <input id="tpNoteInput" class="tp-input" type="text" placeholder="可选：一句话说明哪里不合适（回车直接保存；家族留空由收件 Agent 统一归簇）" value="${esc(p.note || '')}" />
        <div class="tp-actions">
          <button type="button" class="tp-btn-mini" data-tp-close>取消</button>
          <button type="button" class="tp-btn-stage" data-tp-submit>存入暂存池</button>
        </div>
      </div>
    `;
    document.body.appendChild(wrap);

    const close = () => wrap.remove();
    wrap.addEventListener('click', e => { if (e.target === wrap) close(); });
    wrap.querySelectorAll('[data-tp-close]').forEach(b => b.addEventListener('click', close));
    wrap.querySelectorAll('[data-tp-issue]').forEach(btn => {
      btn.addEventListener('click', () => {
        selectedIssue = btn.dataset.tpIssue;
        wrap.querySelectorAll('[data-tp-issue]').forEach(x => x.classList.toggle('sel', x === btn));
      });
    });

    const submit = async () => {
      const note = (wrap.querySelector('#tpNoteInput')?.value || '').trim();
      try {
        const res = await api(API_BASE, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            source: p.source || 'manual',
            issue_type: selectedIssue,
            family: p.family || 'unclassified',
            strategy_id: p.strategy_id || '',
            ref_id: p.ref_id || '',
            symbol: p.symbol || '',
            timeframe: p.timeframe || '',
            direction: p.direction || '',
            signal_time: p.signal_time || '',
            trigger_dt: p.trigger_dt || '',
            net_r: p.net_r ?? null,
            note,
          }),
        });
        if (res.pool) { state.pool = res.pool; updateBadge(); }
        close();
        toast(res.created ? `已暂存 ${res.item.id}（待研共 ${state.pool.pending_total} 条）` : `已更新 ${res.item.id}`);
      } catch (err) {
        toast('暂存失败：' + err.message);
      }
    };

    wrap.querySelector('[data-tp-submit]')?.addEventListener('click', submit);
    const input = wrap.querySelector('#tpNoteInput');
    input?.focus();
    input?.addEventListener('keydown', e => {
      if (e.key === 'Enter') { e.preventDefault(); void submit(); }
      if (e.key === 'Escape') { e.preventDefault(); close(); }
    });
  }

  async function openDrawer() {
    await refresh();
    const existing = document.getElementById('tpDrawerBackdrop');
    if (existing) existing.remove();
    const pool = state.pool;
    const thr = pool.cluster_ready_threshold || 10;
    const issueSummary = Object.entries(pool.counts_by_issue || {})
      .map(([k, n]) => `<span class="tp-tag ${n >= thr ? 'tp-tag-ready' : ''}">${esc(ISSUE_LABEL[k] || k)}: ${n}</span>`).join('');
    const items = [...(pool.items || [])].reverse();

    const wrap = document.createElement('div');
    wrap.id = 'tpDrawerBackdrop';
    wrap.className = 'tp-backdrop';
    wrap.innerHTML = `
      <div class="tp-dialog tp-dialog-wide" role="dialog" aria-label="统一暂存收件池">
        <h3>
          <span>📥 统一暂存收件池（待研 ${pool.pending_total || 0} / 总计 ${pool.total || 0}）</span>
          <button type="button" class="tp-btn-mini" data-tp-close>✕</button>
        </h3>
        <div class="tp-meta">
          <div><b>文件路径</b>：<code>quant_lib/diagnostics/triage_samples_pool.json</code>（攒满 ${thr} 条同构簇再立项）</div>
          <div style="margin-top:4px">${issueSummary || '暂无待研条目'}</div>
        </div>
        <div style="display:flex;gap:8px;margin-bottom:6px">
          <button type="button" class="tp-btn-stage" data-tp-copy>📋 复制待研清单给 Agent</button>
          <button type="button" class="tp-btn-mini" data-tp-refresh>刷新</button>
        </div>
        <div class="tp-list">
          ${items.length ? items.map(it => `
            <div class="tp-row">
              <div>
                <span class="tp-tag">${esc(it.id)}</span>
                <span class="tp-tag">${esc(ISSUE_LABEL[it.issue_type] || it.issue_type)}</span>
                <span class="tp-tag">${esc(it.source)}</span>
                <b>${esc(it.strategy_id || '—')}</b> · ${esc(it.symbol || '')} ${esc(it.timeframe || '')} ${esc(it.direction || '')} ${esc(it.trigger_dt || '')}
                ${it.note ? `<div style="color:#cbd5e1;margin-top:3px">${esc(it.note)}</div>` : ''}
              </div>
              <button type="button" class="tp-btn-mini" data-tp-del="${esc(it.id)}" title="移除此条">删除</button>
            </div>
          `).join('') : '<div style="color:#94a3b8;padding:12px 0">暂存池为空。点击图表上的预备役/影子信号即可一键暂存。</div>'}
        </div>
      </div>
    `;
    document.body.appendChild(wrap);
    const close = () => wrap.remove();
    wrap.addEventListener('click', e => { if (e.target === wrap) close(); });
    wrap.querySelector('[data-tp-close]')?.addEventListener('click', close);
    wrap.querySelector('[data-tp-refresh]')?.addEventListener('click', () => openDrawer());
    wrap.querySelector('[data-tp-copy]')?.addEventListener('click', async () => {
      const pending = (state.pool.items || []).filter(x => (x.status || 'pending') === 'pending');
      const lines = [
        `请读取 quant_lib/diagnostics/triage_samples_pool.json 做只读收件归簇（严禁改公式/跑全市场回测），当前待研 ${pending.length} 条：`,
        ...pending.map(it => `- ${it.id} [${it.issue_type}/${it.source}] ${it.strategy_id} ${it.symbol} ${it.timeframe} ${it.direction} ${it.trigger_dt || it.signal_time}${it.note ? ' | ' + it.note : ''}`),
      ];
      try {
        await navigator.clipboard.writeText(lines.join('\n'));
        toast('已复制待研清单，可直接粘贴给收件 Agent');
      } catch (_) {
        toast('复制失败，请直接让 Agent 读取 quant_lib/diagnostics/triage_samples_pool.json');
      }
    });
    wrap.querySelectorAll('[data-tp-del]').forEach(btn => {
      btn.addEventListener('click', async () => {
        try {
          const res = await api(`${API_BASE}/${encodeURIComponent(btn.dataset.tpDel)}`, { method: 'DELETE' });
          if (res.pool) { state.pool = res.pool; updateBadge(); }
          openDrawer();
        } catch (err) {
          toast('删除失败：' + err.message);
        }
      });
    });
  }

  function decorateBanner(card) {
    const nav = document.querySelector('#modelReviewBanner .mr-banner-nav');
    if (!nav || nav.querySelector('[data-tp-banner-btn]')) return;
    const btn = document.createElement('button');
    btn.type = 'button';
    btn.className = 'tp-btn-mini';
    btn.dataset.tpBannerBtn = '1';
    btn.textContent = '📥 暂存';
    btn.title = '一键暂存到统一收件池';
    btn.addEventListener('click', e => {
      e.preventDefault();
      e.stopPropagation();
      const c = card || root.ModelReviewUI?.state?.card;
      if (!c) return;
      const ev = c.event || {};
      const strats = Array.isArray(c.strategies) ? c.strategies.join(',') : (c.strategy_id || '');
      openQuickStage({
        source: 'model_review',
        strategy_id: strats,
        ref_id: c.card_id || c.id || '',
        symbol: ev.symbol || ev.name || '',
        timeframe: ev.micro_tf || '',
        direction: ev.direction || '',
        signal_time: String(ev.signal_time || ''),
        trigger_dt: ev.trigger_dt || '',
        net_r: typeof c.model?.R === 'number' ? c.model.R : null,
      });
    });
    nav.prepend(btn);
  }

  function init() {
    injectStyles();
    ensureTopbarButton();
    void refresh();
  }

  root.TriagePoolUI = { init, refresh, openQuickStage, openDrawer, setPreviewCard, decorateBanner };

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init);
  else init();
})(window);
