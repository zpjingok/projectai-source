/* 已存样本列表的两个工具（ZPJ 2026-11-09）：
 * 1. 始终按最后保存日期分组（本机日期，按 updated_at，缺失时用 created_at）；组内最近保存的在最上面；
 * 2. 每行左侧常驻勾选框：点勾选框选样本，点行的其他位置照旧打开样本行情；
 *    工具栏只有「清空 / 复制路径 / 复制路径+编号」（ZPJ 2026-11-09：不显示分组开关、已选数、全选）；
 *    复制样本 JSON 的绝对路径，或「路径 + 策略编号 + 样本编号」并自动带给 AI 的指令句。
 * app.js 的 renderSamples 调用 SampleBatch.render(shown, rowHtml, ctx)；sampleList 点击先交给 handleClick。
 * 选择按「策略编号|样本编号」记住，切换策略后仍保留，所以可以跨策略一起复制。 */
(function (root) {
  'use strict';

  // groupByDate stays a state flag (tests switch it), but the page has no toggle for it.
  const state = { groupByDate: true, selected: new Map(), ctx: null, copyFallback: '' };

  const esc = v => String(v ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const keyOf = (sid, id) => String(sid) + '|' + String(id);

  // Sample timestamps are UTC ISO; group by the viewer's local calendar day.
  function localDay(iso) {
    const t = Date.parse(iso || '');
    if (!Number.isFinite(t)) return '';
    const d = new Date(t), p = n => String(n).padStart(2, '0');
    return d.getFullYear() + '-' + p(d.getMonth() + 1) + '-' + p(d.getDate());
  }

  // Newest day first; samples keep their list order inside a day. Undated samples go last.
  // Last-saved time: an edit moves a sample to the top of today's group (ZPJ 2026-11-09).
  const savedAt = x => x.updated_at || x.created_at;
  const savedMs = x => { const t = Date.parse(savedAt(x) || ''); return Number.isFinite(t) ? t : -Infinity; };

  // Newest day first; inside a day the most recently saved sample first. Undated samples go last.
  function groupByDay(samples) {
    const groups = new Map();
    for (const x of samples) {
      const day = localDay(savedAt(x));
      if (!groups.has(day)) groups.set(day, []);
      groups.get(day).push(x);
    }
    for (const items of groups.values()) items.sort((a, b) => savedMs(b) - savedMs(a));
    return [...groups.entries()].sort((a, b) => (a[0] === '' ? 1 : b[0] === '' ? -1 : b[0].localeCompare(a[0])));
  }

  function samplePath(strategy, sample) {
    const folder = String(strategy?.folder_path || '').replace(/\/+$/, '');
    return folder ? folder + '/系统记录/samples/' + sample.id + '.json' : '';
  }

  // Research type named in the AI instruction line, from the strategy's purpose + object
  // (ZPJ 2026-11-09): 入场均线 / 入场好K / 离场均线 / 离场危险K.
  function strategyType(strategy) {
    const purpose = strategy?.purpose || 'entry', object = strategy?.research_object;
    if (purpose === 'evolution') return '行情演变';
    if (purpose === 'entry') return object === 'candles' ? '入场好K' : '入场均线';
    if (purpose === 'exit') return object === 'candles' ? '离场危险K' : '离场均线';
    return String(strategy?.name || strategy?.id || '');
  }

  function entryFor(strategy, sample) {
    return {
      strategyId: String(strategy.id), strategyName: String(strategy.name || ''), strategyType: strategyType(strategy),
      sampleId: String(sample.id), revision: sample.revision ?? null, path: samplePath(strategy, sample),
    };
  }

  function sortedEntries() {
    return [...state.selected.values()].sort((a, b) => a.strategyId.localeCompare(b.strategyId) || a.sampleId.localeCompare(b.sampleId));
  }

  // mode 'paths': one absolute path per line.
  // mode 'ids' (ZPJ 2026-11-09): the instruction line for the AI (type per strategy), a blank line,
  // then one "策略编号/ 样本编号" line per sample, e.g. "STR-V2-0012/ S-0321".
  function buildCopyText(entries, mode) {
    if (mode === 'paths') return entries.map(e => e.path).join('\n');
    const types = [...new Set(entries.map(e => e.strategyType).filter(Boolean))];
    return ['都是模型没识别出来' + types.join('、') + '，帮我提炼条件跑全品种验证', '']
      .concat(entries.map(e => e.strategyId + '/ ' + e.sampleId)).join('\n');
  }

  function strategyCount() { return new Set([...state.selected.values()].map(e => e.strategyId)).size; }

  function renderBar() {
    const bar = root.document?.getElementById('sampleBatchBar');
    if (!bar) return;
    const n = state.selected.size, k = strategyCount();
    let h = '<button type="button" class="sample-batch-btn" data-batch-act="clear"' + (n ? '' : ' disabled') + ' title="取消全部勾选' + (n ? '（已选 ' + n + (k > 1 ? '，' + k + ' 个策略' : '') + '）' : '') + '">清空</button>';
    h += '<button type="button" class="sample-batch-btn" data-batch-act="copy-paths"' + (n ? '' : ' disabled') + ' title="每行一个样本 JSON 的绝对路径">复制路径</button>';
    h += '<button type="button" class="sample-batch-btn" data-batch-act="copy-ids"' + (n ? '' : ' disabled') + ' title="开头自动带给 AI 的指令句，每行一个「策略编号/ 样本编号」，可跨策略">复制路径+编号</button>';
    if (state.copyFallback) h += '<textarea class="sample-batch-fallback" readonly rows="3" aria-label="手动复制">' + esc(state.copyFallback) + '</textarea>';
    bar.innerHTML = h;
  }

  // The checkbox cell (data-pick) selects; the row itself (data-sample) keeps opening the sample in app.js.
  function rowWrap(strategy, sample, html) {
    const on = state.selected.has(keyOf(strategy.id, sample.id));
    return '<div class="sample-pick' + (on ? ' picked' : '') + '"><span class="sample-pick-box" data-pick="' + esc(sample.id) + '" title="勾选以复制路径"><input type="checkbox" tabindex="-1" aria-label="选择 ' + esc(sample.id) + '"' + (on ? ' checked' : '') + '></span>' + html + '</div>';
  }

  function render(shown, rowHtml, ctx) {
    state.ctx = { ...ctx, shown };
    const strategy = ctx.strategy;
    renderBar();
    if (!shown.length || !strategy) return '';
    if (!state.groupByDate) return shown.map(x => rowWrap(strategy, x, rowHtml(x))).join('');
    return groupByDay(shown).map(([day, items]) => {
      const head = '<div class="sample-day-head"><strong>' + esc(day || '日期未知') + '</strong><span>' + items.length + ' 个</span>' +
        '<button type="button" class="quiet-btn" data-pick-day="' + esc(day) + '">选这一天</button></div>';
      return head + items.map(x => rowWrap(strategy, x, rowHtml(x))).join('');
    }).join('');
  }

  function rerender() { state.ctx?.rerender?.(); }
  function toggle(sample) {
    const strategy = state.ctx?.strategy;
    if (!strategy || !sample) return;
    const k = keyOf(strategy.id, sample.id);
    if (state.selected.has(k)) state.selected.delete(k); else state.selected.set(k, entryFor(strategy, sample));
  }

  // Returns true when the click was a selection action (app.js then skips opening / editing the sample).
  function handleClick(e) {
    const ctx = state.ctx;
    const dayBtn = e.target.closest?.('[data-pick-day]');
    if (dayBtn && ctx) {
      const day = dayBtn.dataset.pickDay, items = ctx.shown.filter(x => localDay(savedAt(x)) === day);
      const allOn = items.every(x => state.selected.has(keyOf(ctx.strategy.id, x.id)));
      for (const x of items) {
        const k = keyOf(ctx.strategy.id, x.id);
        if (allOn) state.selected.delete(k); else state.selected.set(k, entryFor(ctx.strategy, x));
      }
      rerender();
      return true;
    }
    const box = e.target.closest?.('[data-pick]');
    if (!box || !ctx) return false; // a click on the row itself opens the sample as before
    toggle(ctx.shown.find(x => String(x.id) === box.dataset.pick));
    rerender();
    return true;
  }

  async function copy(mode) {
    const text = buildCopyText(sortedEntries(), mode);
    if (!text) return;
    try {
      await root.navigator.clipboard.writeText(text);
      state.copyFallback = '';
      toast('已复制 ' + state.selected.size + ' 个样本' + (mode === 'paths' ? '的路径' : '的路径和编号'));
    } catch (_) {
      state.copyFallback = text;
      toast('浏览器未开放剪贴板权限，请从下方文本框手动复制');
    }
    renderBar();
  }

  function toast(msg) {
    const el = root.document?.getElementById('toast');
    if (!el) return;
    el.textContent = msg;
    el.classList.add('show');
    clearTimeout(toast.timer);
    toast.timer = setTimeout(() => el.classList.remove('show'), 3000);
  }

  function onBarClick(e) {
    const btn = e.target.closest?.('[data-batch-act]');
    if (!btn) return;
    const act = btn.dataset.batchAct;
    if (act === 'clear') { state.selected.clear(); state.copyFallback = ''; rerender(); }
    else if (act === 'copy-paths') void copy('paths');
    else if (act === 'copy-ids') void copy('ids');
  }

  function bind() { root.document?.getElementById('sampleBatchBar')?.addEventListener('click', onBarClick); }
  if (root.document?.readyState === 'loading') root.document.addEventListener('DOMContentLoaded', bind); else bind();
  // The list may already have been drawn before this file loaded.
  root.ResearchUI?.renderSamples?.();

  const api = { render, handleClick, groupByDay, localDay, samplePath, strategyType, buildCopyText, _state: state };
  root.SampleBatch = api;
  if (typeof module !== 'undefined') module.exports = api;
})(typeof window === 'undefined' ? globalThis : window);
