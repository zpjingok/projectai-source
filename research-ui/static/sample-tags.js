/* 当前样本的标签（ZPJ 2026-11-12）。
 * - 标签存在 research_meta.groups；表单里的「组别」输入框 #metaGroups 是唯一来源（app.js 保存时从它读），
 *   本文件只改那个输入框并发 input 事件（app.js 据此标记有改动）。
 * - 新画的样本自动按S线笔建议（MA3 不算，如 3/5/10 → 2-MAs、MA5-10），画笔改了会跟着更新；
 *   用户手动加 / 删过之后不再自动改（可点「按S线笔重新建议」）。打开已存样本时不自动改，只显示建议。
 * - 标签按首字符分行：数字开头 = 均线条数（2-MAs），MA 开头 = 均线配对（MA5-10），其余 = 自定义。
 * - 所有标签一次全部列出（不用下拉，ZPJ 2026-11-12）：点了 = 加上（深色），再点 = 取消；虚线框 = S线笔建议但没选上。
 * 规则、预置标签、按S线笔建议的算法都在 sample-batch.js（SampleBatch.suggestTags / tagRows）。 */
(function (root) {
  'use strict';

  const esc = v => String(v ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const B = () => root.SampleBatch;
  const app = () => root.ResearchUI?.evolutionEventState?.();
  const field = () => root.document?.getElementById('metaGroups');
  const readTags = () => String(field()?.value || '').split(',').map(x => x.trim()).filter(Boolean);
  const same = (a, b) => a.length === b.length && a.every((x, i) => x === b[i]);

  function writeTags(tags) {
    const f = field();
    if (!f) return;
    const value = [...new Set(tags)].join(', ');
    if (f.value === value) return;
    f.value = value;
    f.dispatchEvent(new Event('input', { bubbles: true }));   // app.js: mark the draft as changed
  }

  // New drafts follow the S-line pens until the user edits the tags by hand.
  function autoSuggest(s) {
    const d = s?.draft;
    if (!d || s.editingId || d._tagsManual || !B()?.suggestTags) return;
    const want = B().suggestTags(d), prev = d._autoTags || [];
    if (same(want, prev)) return;
    const kept = readTags().filter(t => !prev.includes(t));
    d._autoTags = want;
    writeTags([...want, ...kept]);
  }

  function setHtml(el, html) { if (el._tagHtml !== html) { el.innerHTML = html; el._tagHtml = html; } }

  function render() {
    const s = app(), batch = B();
    const boxes = root.document?.querySelectorAll?.('.sample-tag-editor') || [];
    if (!boxes.length || !batch) return;
    if (!s?.strategy || !s.draft) { boxes.forEach(b => { b.hidden = true; }); return; }
    autoSuggest(s);
    const tags = readTags(), suggestion = batch.suggestTags(s.draft);
    // Every tag shown at once (ZPJ 2026-11-12): click = on, click again = off. Dark = on; dashed = S-line suggestion not on.
    const all = [...new Set([...batch.allTags(s.samples), ...suggestion, ...tags])];
    const chip = t => { const on = tags.includes(t), hint = !on && suggestion.includes(t);
      return [t, '<button type="button" class="sample-tag' + (on ? ' on' : hint ? ' hint' : '') + '" data-tag-toggle="' + esc(t) + '" title="' + (on ? '已加，点一下取消' : hint ? 'S线笔建议，点一下加上' : '点一下加上') + '">' + esc(t) + '</button>']; };
    const auto = !s.editingId && !s.draft._tagsManual && (s.draft._autoTags || []).length;
    const missing = suggestion.filter(t => !tags.includes(t));
    let html = '<div class="sample-tag-editor-head"><strong>标签</strong><span class="tool-help">' +
      (auto ? '已按S线笔自动选上，点标签加 / 取消' : '点标签加上，再点取消') + '</span>' +
      (missing.length && !auto ? '<button type="button" class="sample-batch-btn" data-tag-resuggest="1" title="按当前S线笔重新选建议标签（保留自定义标签）">按S线笔重新建议</button>' : '') + '</div>';
    html += batch.tagRows(all.map(chip)).map(([, v]) => '<div class="sample-tag-row">' + v.join('') + '</div>').join('');
    html += '<div class="sample-tag-new"><input type="text" class="sample-tag-input" maxlength="60" placeholder="新标签，回车添加"></div>';
    boxes.forEach(b => { b.hidden = false; setHtml(b, html); });
  }

  function edit(fn) {
    const s = app();
    if (s?.draft) s.draft._tagsManual = true;
    writeTags(fn(readTags()));
    render();
  }

  function onClick(e) {
    const tog = e.target.closest?.('[data-tag-toggle]'), re = e.target.closest?.('[data-tag-resuggest]');
    if (tog) { const t = tog.dataset.tagToggle; edit(tags => tags.includes(t) ? tags.filter(x => x !== t) : [...tags, t]); }
    else if (re) {
      const s = app(), want = B().suggestTags(s?.draft);
      const auto = new Set([...(s?.draft?._autoTags || []), ...readTags().filter(t => B().tagKind(t) !== 'other')]);
      if (s?.draft) { s.draft._tagsManual = false; s.draft._autoTags = want; }
      writeTags([...want, ...readTags().filter(t => !auto.has(t))]);
      render();
    }
  }
  function onKey(e) {
    if (e.key !== 'Enter' || !e.target.classList?.contains('sample-tag-input')) return;
    e.preventDefault();
    const t = B()?.cleanTag(e.target.value);
    if (!t) return;
    B()?.rememberTag?.(t);
    edit(tags => [...tags, t]);
  }

  function bind() {
    root.document?.querySelectorAll?.('.sample-tag-editor').forEach(b => { b.addEventListener('click', onClick); b.addEventListener('keydown', onKey); });
    // Typing in the 组别 field itself also counts as a manual edit.
    field()?.addEventListener('input', e => { if (e.isTrusted) { const s = app(); if (s?.draft) s.draft._tagsManual = true; render(); } });
  }
  if (root.document?.readyState === 'loading') root.document.addEventListener('DOMContentLoaded', bind); else if (root.document) bind();

  const api = { render, readTags };
  root.SampleTags = api;
  if (typeof module !== 'undefined') module.exports = api;
})(typeof window === 'undefined' ? globalThis : window);
