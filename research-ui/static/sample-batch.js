/* 已存样本列表的两个工具（ZPJ 2026-11-09）：
 * 1. 始终按最后保存日期分组（本机日期，按 updated_at，缺失时用 created_at）；组内最近保存的在最上面；
 * 2. 每行左侧常驻勾选框：点勾选框选样本，点行的其他位置照旧打开样本行情；
 *    工具栏只有「清空 / 复制路径 / 复制路径+编号」（ZPJ 2026-11-09：不显示分组开关、已选数、全选）；
 *    复制样本 JSON 的绝对路径，或只复制「策略编号/样本编号」、逗号分隔（ZPJ 2026-11-11：不带指令句）。
 * app.js 的 renderSamples 调用 SampleBatch.render(shown, rowHtml, ctx)；sampleList 点击先交给 handleClick。
 * 行情图下方点某个已存样本的标签后，「已存样本」列表只显示这个样本（行情演变带上同一段行情的其他周期），
 *   上方写「只看图上点的 …」，点「看全部」恢复（ZPJ 2026-11-12）。
 * 换研究就清空勾选（ZPJ 2026-11-12：原来跨研究保留，看不见的勾选会混进复制结果），复制的只是当前研究的样本。
 * 行情演变（ZPJ 2026-11-10）：同一段行情在几个周期上各存的样本（同一事件编号，见 evolution-event.js）
 * 合成一行显示（最近保存的那个），下面列出各周期「60m · 15m · 5m」，点哪个周期就打开哪个样本；勾这一行 = 勾整个事件。
 * 标签（ZPJ 2026-11-12）：存在 research_meta.groups；每行下面显示标签，点标签 = 只看带它的样本；
 * 勾选样本后「打标签」：点一下标签 = 勾选的都加上，再点一下 = 都去掉（ZPJ 2026-11-12，不分加 / 去模式），可输入新标签；
 * 标签按首字符分行：数字开头 = 均线条数（2-MAs）、MA 开头 = 均线配对（MA5-10）、其余 = 自定义；
 * 工具栏下方「按标签筛选」列出本研究所有标签和个数，可多选（同时带这些标签的样本）；当前样本的标签框见 sample-tags.js；
 * 「按S线笔建议」= 按S线笔画在哪几条均线上加「2-MAs」「MA5-10」（MA3 不算），只在点按钮时做。每改一个样本追加一个新版本。
 * K线研究（好K / 危险K，research_object = candles）用另一套标签（ZPJ 2026-11-14）：K1 / K2 / K3 / K>3 = K线框里有几根K，
 *   加 顶分型 / 底分型 / 顺势K；自定义标签也各存各的，均线研究的标签不出现在K线研究里，反过来也一样。
 *   「按K线根数建议」按冻结行情数框里的K线根数（接口 /samples/<id>/candle-bars），换掉旧的 K 根数标签，只在点按钮时做。 */
(function (root) {
  'use strict';

  // groupByDate stays a state flag (tests switch it), but the page has no toggle for it.
  const state = { groupByDate: true, selected: new Map(), ctx: null, copyFallback: '', tagFilter: new Set(), tagPanel: false, tagBusy: false, labelFocus: null };

  // ---- 标签（ZPJ 2026-11-12）：存在样本的 research_meta.groups（原「分组」字段，可多个）。----
  // 预置标签之外可以自己加；「按S线笔建议」/「按K线根数建议」只在点按钮时给勾选的样本加，MA3 不算（ZPJ）。
  // Two separate tag sets (ZPJ 2026-11-14): MA studies (and 行情演变) vs K studies (research_object "candles":
  // 好K / 危险K). Each has its own presets and its own remembered custom tags; one never shows in the other.
  const PRESETS = {
    ma: ['2-MAs', '3-MAs', 'MA5-10', 'MA10-20', 'MA5-20', 'MA20-35'],
    candles: ['K1', 'K2', 'K3', 'K>3', '顶分型', '底分型', '顺势K'],
  };
  const PRESET_TAGS = PRESETS.ma;
  const K_SHAPE_TAGS = ['顶分型', '底分型', '顺势K'];
  const tagFamily = strategy => strategy?.research_object === 'candles' ? 'candles' : 'ma';
  const curFamily = () => tagFamily(state.ctx?.strategy || root.ResearchUI?.evolutionEventState?.()?.strategy);
  /* __AI_SAMPLE_TAGS_START__ */
  const AI_SAMPLE_TAGS = {};
  /* __AI_SAMPLE_TAGS_END__ */
  const isAiTag = t => /^AI:/i.test(String(t || ''));
  const userTagsOf = x => (Array.isArray(x?.research_meta?.groups) ? x.research_meta.groups : []).map(String).filter(Boolean);
  function resolveStrategyId(x, strategyId) {
    return String(strategyId || x?.strategy_id || state.ctx?.strategy?.id || root.ResearchUI?.evolutionEventState?.()?.strategy?.id || '');
  }
  function aiTagsOf(x, strategyId) {
    if (!x || !x.contract_id) return [];
    const sid = resolveStrategyId(x, strategyId);
    const id = String(x.id || '');
    if (!sid || !id) return [];
    const mapped = AI_SAMPLE_TAGS[sid + '/' + id];
    return Array.isArray(mapped) && mapped.length ? [...mapped] : ['AI:未研究'];
  }
  const tagsOf = (x, strategyId) => {
    const user = userTagsOf(x);
    const ai = aiTagsOf(x, strategyId);
    return ai.length ? [...new Set([...user, ...ai])] : user;
  };
  const CUSTOM_KEYS = { ma: 'researchUI.customSampleTags', candles: 'researchUI.customSampleTags.candles' };
  function customTags(family = curFamily()) { try { return JSON.parse(root.localStorage?.getItem(CUSTOM_KEYS[family] || CUSTOM_KEYS.ma) || '[]').filter(x => typeof x === 'string'); } catch (_) { return []; } }
  const HIDDEN_KEYS = { ma: 'researchUI.hiddenSampleTags', candles: 'researchUI.hiddenSampleTags.candles' };
  function hiddenTags(family = curFamily()) { try { return JSON.parse(root.localStorage?.getItem(HIDDEN_KEYS[family] || HIDDEN_KEYS.ma) || '[]').filter(x => typeof x === 'string'); } catch (_) { return []; } }
  function rememberTag(tag, family = curFamily()) { try { const list = [...new Set([...customTags(family), tag])]; root.localStorage?.setItem(CUSTOM_KEYS[family] || CUSTOM_KEYS.ma, JSON.stringify(list)); root.localStorage?.setItem(HIDDEN_KEYS[family] || HIDDEN_KEYS.ma, JSON.stringify(hiddenTags(family).filter(t => t !== tag))); } catch (_) {} }
  function deleteTag(tag, family = curFamily()) { try { if (!root.localStorage) return false; root.localStorage.setItem(HIDDEN_KEYS[family] || HIDDEN_KEYS.ma, JSON.stringify([...new Set([...hiddenTags(family), tag])])); state.tagFilter.delete(tag); return true; } catch (_) { return false; } }
  const visibleTags = (tags, family = curFamily()) => { const hidden = new Set(hiddenTags(family)); return tags.filter(t => !hidden.has(t)); };
  function allTags(samples, family = curFamily()) {
    return visibleTags([...new Set([...(PRESETS[family] || PRESETS.ma), ...customTags(family), ...((samples || state.ctx?.all || state.ctx?.shown || []).flatMap(userTagsOf))])], family);
  }
  // Rows. MA studies by first character (ZPJ 2026-11-12): digit = how many MAs (2-MAs), "MA" = the MA pair (MA5-10), else custom.
  // K studies: K1/K2/K3/K>3 = how many bars in the K box, then 顶分型/底分型/顺势K, then custom. AI:* tags go on their own row.
  const isKCount = t => /^K(\d+|>\d+)$/i.test(String(t));
  function tagKind(t, family = curFamily()) {
    const s = String(t);
    if (isAiTag(s)) return 'ai';
    if (family === 'candles') return isKCount(s) ? 'count' : K_SHAPE_TAGS.includes(s) ? 'shape' : 'other';
    return /^\d/.test(s) ? 'count' : /^ma/i.test(s) ? 'pair' : 'other';
  }
  const KIND_ORDER = ['count', 'pair', 'shape', 'other', 'ai'];
  // items: tag strings, or [tag, html] pairs; returns [[kind, values]] in row order, empty rows dropped.
  function tagRows(items, family = curFamily()) {
    const rows = new Map(KIND_ORDER.map(k => [k, []]));
    for (const it of items) { const [t, v] = Array.isArray(it) ? it : [it, it]; rows.get(tagKind(t, family)).push(v); }
    return [...rows.entries()].filter(([, v]) => v.length);
  }
  // Tags made by a suggestion (replaced when the suggestion changes); hand-picked ones are never touched.
  const isAutoKind = (t, family = curFamily()) => ['count', 'pair'].includes(tagKind(t, family));
  const kCountTag = n => !(n > 0) ? null : n <= 3 ? 'K' + n : 'K>3';
  // The K box a K study is about: 好K (entry) -> entry_candles, 危险K (exit) -> exit_candles; else whichever exists.
  function candleBoxKey(x, strategy) {
    const purpose = strategy?.purpose || x?.purpose;
    const first = purpose === 'exit' ? 'exit_candles' : 'entry_candles', second = first === 'exit_candles' ? 'entry_candles' : 'exit_candles';
    return x?.[first] ? first : x?.[second] ? second : null;
  }
  function countBarsInBox(box, bars) {
    const a = Number(box?.start_time), b = Number(box?.end_time);
    if (!Number.isFinite(a) || !Number.isFinite(b) || !Array.isArray(bars)) return 0;
    const lo = Math.min(a, b), hi = Math.max(a, b);
    return bars.filter(r => { const t = Number(r?.time); return Number.isFinite(t) && t >= lo && t <= hi; }).length;
  }
  // MA studies: S-line pens (S-Trend pullback_end_evidence, or the evolution entry pens) -> e.g. ["2-MAs", "MA5-10"]. MA3 is not counted.
  // K studies: bars in the K box -> ["K1"] .. ["K>3"]; counted on opts.bars (the chart), or opts.counts from /candle-bars.
  function suggestTags(x, opts = {}) {
    const strategy = opts.strategy || state.ctx?.strategy || root.ResearchUI?.evolutionEventState?.()?.strategy;
    if (tagFamily(strategy) === 'candles') {
      const key = candleBoxKey(x, strategy);
      if (!key) return [];
      const n = opts.counts ? Number(opts.counts[key]) : countBarsInBox(x[key], opts.bars);
      const tag = kCountTag(n);
      return tag ? visibleTags([tag], 'candles') : [];
    }
    const roles = ['pullback_end_evidence', 'evolution_entry_ma'];
    const periods = [...new Set((x?.ma_segments || []).filter(m => roles.includes(m.semantic_role)).map(m => Number(m.period)).filter(n => Number.isFinite(n) && n !== 3))].sort((a, b) => a - b);
    if (!periods.length) return [];
    return visibleTags([periods.length === 1 ? '1-MA' : periods.length + '-MAs', 'MA' + periods.join('-')], 'ma');
  }
  // Apply a suggestion to existing tags: K studies keep one K-count tag (a new count replaces the old one);
  // MA studies only add (as before).
  function mergeSuggestion(before, add, family = curFamily()) {
    if (family === 'candles' && add.some(isKCount)) return [...add, ...before.filter(t => !isKCount(t) && !add.includes(t))];
    return [...new Set([...before, ...add])];
  }
  const suggestLabel = (family = curFamily()) => family === 'candles' ? '按K线根数建议' : '按S线笔建议';
  function cleanTag(t) { return String(t || '').trim().replace(/[,，\s]+/g, '-').slice(0, 60); }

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
  // mode 'ids' (ZPJ 2026-11-11): only the sample names, comma-separated, no instruction text,
  // e.g. "STR-V2-0015/S-0387,STR-V2-0015/S-0389" (no space after the slash, like everywhere else).
  function buildCopyText(entries, mode) {
    if (mode === 'paths') return entries.map(e => e.path).join('\n');
    return entries.map(e => e.strategyId + '/' + e.sampleId).join(',');
  }

  function strategyCount() { return new Set([...state.selected.values()].map(e => e.strategyId)).size; }

  function renderBar() {
    const bar = root.document?.getElementById('sampleBatchBar');
    if (!bar) return;
    const n = state.selected.size, k = strategyCount();
    // Quick tag filter on top (ZPJ 2026-11-12): every tag always shown with its count; click = only those samples,
    // click again = off; several picked = samples carrying all of them. Tags no sample has yet are greyed.
    const pool = state.ctx?.all || [];
    const counts = new Map(); for (const x of pool) for (const t of tagsOf(x)) counts.set(t, (counts.get(t) || 0) + 1);
    const AI_STATUS_ORDER = ['AI:已精剖', 'AI:已入库', 'AI:未研究'];
    const aiPoolTags = [...new Set([...counts.keys()].filter(isAiTag))].sort((a, b) => {
      const ia = AI_STATUS_ORDER.indexOf(a), ib = AI_STATUS_ORDER.indexOf(b);
      if (ia !== -1 || ib !== -1) return (ia === -1 ? 99 : ia) - (ib === -1 ? 99 : ib);
      return a.localeCompare(b);
    });
    const ftags = [...new Set([...allTags(pool), ...aiPoolTags, ...state.tagFilter])];
    const lf = state.labelFocus;
    let h = lf && lf.strategyId === String(state.ctx?.strategy?.id || '') ? '<div class="sample-label-focus">只看图上点的 <strong>' + esc(lf.strategyId + '/' + lf.sampleId) + '</strong><button type="button" class="sample-batch-btn" data-batch-act="unfocus-label" title="显示全部已存样本">看全部</button></div>' : '';
    h += '<div class="sample-tag-filterbar"><div class="sample-tag-filterhead"><span class="tool-help">标签筛选' + (state.tagFilter.size ? '：' + (state.ctx?.shown?.length || 0) + ' 个' : '（点一下只看这类，再点取消）') + '</span>' +
      (state.tagFilter.size ? '<button type="button" class="sample-batch-btn" data-batch-act="untag-filter">清除筛选</button>' : '') + '</div>' +
      tagRows(ftags.map(t => { const c = counts.get(t) || 0, on = state.tagFilter.has(t);
        return [t, '<button type="button" class="sample-tag' + (isAiTag(t) ? ' ai-tag' : '') + (on ? ' on' : c ? '' : ' empty') + '" data-tag-filter="' + esc(t) + '"' + (c || on ? '' : ' disabled') + ' title="' + (c ? (on ? '再点取消筛选' : '只看带「' + esc(t) + '」的 ' + c + ' 个样本') : '还没有样本带这个标签') + '">' + esc(t) + ' ' + c + '</button>']; }))
        .map(([, v]) => '<div class="sample-tag-row">' + v.join('') + '</div>').join('') + '</div>';
    h += '<button type="button" class="sample-batch-btn" data-batch-act="clear"' + (n ? '' : ' disabled') + ' title="取消全部勾选' + (n ? '（已选 ' + n + (k > 1 ? '，' + k + ' 个策略' : '') + '）' : '') + '">清空</button>';
    h += '<button type="button" class="sample-batch-btn" data-batch-act="copy-paths"' + (n ? '' : ' disabled') + ' title="每行一个样本 JSON 的绝对路径">复制路径</button>';
    h += '<button type="button" class="sample-batch-btn" data-batch-act="copy-ids"' + (n ? '' : ' disabled') + ' title="只复制「策略编号/样本编号」，逗号分隔，可跨策略">复制路径+编号</button>';
    h += '<button type="button" class="sample-batch-btn' + (state.tagPanel ? ' on' : '') + '" data-batch-act="tags"' + (n ? '' : ' disabled') + ' title="给勾选的样本加 / 去标签">打标签</button>';
    if (state.tagPanel && n) {
      const sel = selectedSamples();
      const chip = t => { const k = sel.filter(x => userTagsOf(x).includes(t)).length;
        return [t, '<button type="button" class="sample-tag' + (k === sel.length && k ? ' on' : k ? ' part' : '') + '" data-tag-apply="' + esc(t) + '"' + (state.tagBusy ? ' disabled' : '') +
          ' title="' + (k === sel.length && k ? '勾选的都有，点一下全部去掉' : '点一下加给勾选的 ' + n + ' 个样本') + '">' + esc(t) + (k && k < sel.length ? ' ' + k + '/' + sel.length : '') + '</button>']; };
      h += '<div class="sample-tag-panel"><span class="tool-help">点标签 = 勾选的 ' + n + ' 个样本都加上；再点一次 = 都去掉（深色 = 都有，带数字 = 部分有）</span>' +
        tagRows(allTags().map(chip)).map(([, v]) => '<div class="sample-tag-row">' + v.join('') + '</div>').join('') +
        '<div class="sample-tag-new"><input id="sampleTagNew" type="text" maxlength="60" placeholder="新标签，回车添加给勾选的样本"><button type="button" class="sample-batch-btn" data-batch-act="tag-new"' + (state.tagBusy ? ' disabled' : '') + '>添加</button>' +
        '<button type="button" class="sample-batch-btn" data-batch-act="tag-suggest"' + (state.tagBusy ? ' disabled' : '') + ' title="' + (curFamily() === 'candles' ? '按每个样本K线框里有几根K，加「K1」「K2」「K3」「K>3」（换掉原来的根数标签）' : '按每个样本的S线笔画在哪几条均线上，加「2-MAs」「MA5-10」这类标签（MA3 不算）') + '">' + suggestLabel() + '</button></div></div>';
    }
    if (state.copyFallback) h += '<textarea class="sample-batch-fallback" readonly rows="3" aria-label="手动复制">' + esc(state.copyFallback) + '</textarea>';
    bar.innerHTML = h;
  }

  // The checkbox cell (data-pick) selects; the row itself (data-sample) keeps opening the sample in app.js.
  function rowWrap(strategy, sample, html) {
    const on = state.selected.has(keyOf(strategy.id, sample.id));
    return '<div class="sample-pick' + (on ? ' picked' : '') + '"><span class="sample-pick-box" data-pick="' + esc(sample.id) + '" title="勾选以复制路径"><input type="checkbox" tabindex="-1" aria-label="选择 ' + esc(sample.id) + '"' + (on ? ' checked' : '') + '></span>' + html + '</div>';
  }

  const TF_ORDER = ['1m', '3m', '5m', '10m', '15m', '30m', 's30m', '60m', 's60m', '120m', 's120m', '240m', '1d', '2d', '4d', '5d', '8d', '20d', '1w', '2w', '1mo'];
  const tfRank = tf => { const i = TF_ORDER.indexOf(String(tf || '')); return i < 0 ? -1 : i; };
  function eventKeyOf(strategy, x) {
    if (root.EvolutionEvent?.eventKey) return root.EvolutionEvent.eventKey(x, strategy.id);
    return String(x?.research_meta?.event_id || '').trim() || String(strategy.id) + '/' + String(x.id);
  }
  // Evolution only: one row per event (its most recently saved sample); groups maps that row's id -> all members.
  function collapseEvents(shown, strategy) {
    const groups = new Map();
    if (strategy?.purpose !== 'evolution') return { rows: shown, groups };
    const byKey = new Map();
    for (const x of shown) { const k = eventKeyOf(strategy, x); if (!byKey.has(k)) byKey.set(k, []); byKey.get(k).push(x); }
    const rep = new Set();
    for (const list of byKey.values()) {
      const top = list.slice().sort((a, b) => savedMs(b) - savedMs(a))[0];
      rep.add(top);
      if (list.length > 1) groups.set(String(top.id), list.slice().sort((a, b) => tfRank(b.timeframe) - tfRank(a.timeframe) || savedMs(b) - savedMs(a)));
    }
    return { rows: shown.filter(x => rep.has(x)), groups };
  }
  function eventChips(x) {
    const list = state.ctx?.groups?.get(String(x.id));
    if (!list) return '';
    return '<span class="sample-event-tfs" title="同一段行情在各周期的样本，点周期打开">同段' + list.map(m =>
      '<button type="button" class="evo-tf' + (m === x ? ' current' : '') + '" data-sample="' + esc(m.id) + '" title="' + esc(m.id) + '">' + esc(m.timeframe) + '</button>').join('') + '</span>';
  }
  const membersOf = x => state.ctx?.groups?.get(String(x.id)) || [x];

  function tagChips(x) {
    const tags = tagsOf(x);
    if (!tags.length) return '';
    const ordered = tagRows(tags).flatMap(([, v]) => v);
    return '<span class="sample-tags">' + ordered.map(t => '<button type="button" class="sample-tag' + (isAiTag(t) ? ' ai-tag' : '') + (state.tagFilter.has(t) ? ' on' : '') + '" data-tag-filter="' + esc(t) + '" title="' + (isAiTag(t) ? 'AI研究标记（只读）：只看带「' + esc(t) + '」的样本（再点取消）' : '筛选：只看带「' + esc(t) + '」的样本（再点取消）') + '">' + esc(t) + '</button>').join('') + '</span>';
  }

  function render(shown, rowHtml, ctx) {
    const strategy = ctx.strategy;
    // A different study: start with no ticks, no tag panel and no tag filter (tags differ per study).
    const sid = strategy ? String(strategy.id) : null;
    if (sid !== state.lastStrategyId) {
      if (state.lastStrategyId !== undefined) { state.selected.clear(); state.copyFallback = ''; state.tagPanel = false; state.tagFilter.clear();
        if (state.labelFocus && state.labelFocus.strategyId !== sid) state.labelFocus = null; }
      state.lastStrategyId = sid;
    }
    const all = shown;
    const lf = state.labelFocus;
    if (lf && strategy && lf.strategyId === String(strategy.id)) {
      const hit = shown.find(x => String(x.id) === lf.sampleId);
      // Evolution: keep the whole event (its other timeframes) together.
      const key = hit && strategy.purpose === 'evolution' ? eventKeyOf(strategy, hit) : null;
      shown = shown.filter(x => String(x.id) === lf.sampleId || (key && eventKeyOf(strategy, x) === key));
    }
    if (state.tagFilter.size) shown = shown.filter(x => { const t = tagsOf(x); return [...state.tagFilter].every(f => t.includes(f)); });
    const { rows, groups } = collapseEvents(shown, strategy);
    state.ctx = { ...ctx, all, shown, rows, groups };
    root.SampleTags?.render?.();
    renderBar();
    if (!rows.length || !strategy) return '';
    // app.js puts tags and same-move timeframes on the card's second line (rowHtml.inlineExtras); others get them below.
    const line = x => rowHtml.inlineExtras ? rowWrap(strategy, x, rowHtml(x, tagChips(x) + eventChips(x)))
      : rowWrap(strategy, x, rowHtml(x)) + tagChips(x) + eventChips(x);
    if (!state.groupByDate) return rows.map(line).join('');
    return groupByDay(rows).map(([day, items]) => {
      const head = '<div class="sample-day-head"><strong>' + esc(day || '日期未知') + '</strong><span>' + items.length + ' 个</span>' +
        '<button type="button" class="quiet-btn" data-pick-day="' + esc(day) + '">选这一天</button></div>';
      return head + items.map(line).join('');
    }).join('');
  }

  function rerender() { state.ctx?.rerender?.(); }
  function toggle(sample) {
    const strategy = state.ctx?.strategy;
    if (!strategy || !sample) return;
    const on = state.selected.has(keyOf(strategy.id, sample.id));
    for (const m of membersOf(sample)) {
      const k = keyOf(strategy.id, m.id);
      if (on) state.selected.delete(k); else state.selected.set(k, entryFor(strategy, m));
    }
  }

  // Returns true when the click was a selection action (app.js then skips opening / editing the sample).
  function handleClick(e) {
    const ctx = state.ctx;
    const dayBtn = e.target.closest?.('[data-pick-day]');
    if (dayBtn && ctx) {
      const day = dayBtn.dataset.pickDay, items = (ctx.rows || ctx.shown).filter(x => localDay(savedAt(x)) === day).flatMap(membersOf);
      const allOn = items.every(x => state.selected.has(keyOf(ctx.strategy.id, x.id)));
      for (const x of items) {
        const k = keyOf(ctx.strategy.id, x.id);
        if (allOn) state.selected.delete(k); else state.selected.set(k, entryFor(ctx.strategy, x));
      }
      rerender();
      return true;
    }
    const chip = e.target.closest?.('[data-tag-filter]');
    if (chip) { toggleFilter(chip.dataset.tagFilter); return true; }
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

  async function saveTags(change) {
    const ui = root.ResearchUI, app = ui?.evolutionEventState?.();
    const entries = sortedEntries();
    if (!entries.length || state.tagBusy) return;
    state.tagBusy = true; renderBar();
    let changed = 0, same = 0, failed = 0, skipped = 0;
    for (const e of entries) {
      try {
        const base = '/api/strategies/' + encodeURIComponent(e.strategyId) + '/samples/' + encodeURIComponent(e.sampleId);
        const got = await (await root.fetch(base)).json();
        const sample = got?.sample;
        if (!sample) { failed++; continue; }
        const before = userTagsOf(sample), want = await change(sample, before, e);
        if (want === null) { skipped++; continue; }
        if (want.length === before.length && want.every((t, i) => t === before[i])) { same++; continue; }
        const r = await root.fetch(base, { method: 'PATCH', headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ research_meta: { ...(sample.research_meta || {}), groups: want }, expected_revision: sample.revision ?? 1 }) });
        const out = await r.json();
        if (!r.ok || !out?.sample) { failed++; console.warn('[标签] 保存失败', e.strategyId + '/' + e.sampleId, out?.error); continue; }
        changed++;
        e.revision = out.sample.revision;
        // Keep the open list and an open editor on the new revision (otherwise its next save would conflict).
        if (app && String(app.strategy?.id) === e.strategyId) {
          const i = (app.samples || []).findIndex(x => String(x.id) === e.sampleId);
          if (i >= 0) app.samples[i] = out.sample;
          if (String(app.editingId) === e.sampleId) {
            app.editingSampleRevision = Number(out.sample.revision);
            if (app.savedEditingContext) app.savedEditingContext.revision = Number(out.sample.revision);
            if (app.draft) app.draft.research_meta = { ...(app.draft.research_meta || {}), groups: want };
            const field = root.document?.getElementById('metaGroups'); if (field) field.value = want.join(', ');
          }
        }
      } catch (err) { failed++; console.warn('[标签] 保存失败', e.strategyId + '/' + e.sampleId, err); }
    }
    state.tagBusy = false;
    rerender();
    toast('标签：' + [changed && '改了 ' + changed + ' 个', same && same + ' 个本来就是', skipped && skipped + (curFamily() === 'candles' ? ' 个没有K线框、跳过' : ' 个没有S线笔、跳过'), failed && failed + ' 个失败（见浏览器控制台）'].filter(Boolean).join('，'));
  }
  // Selected samples as currently known on this page (another study's samples are fetched when saving).
  function selectedSamples() {
    const list = [...(state.ctx?.all || []), ...(root.ResearchUI?.evolutionEventState?.()?.samples || [])];
    return sortedEntries().map(e => list.find(x => String(x.id) === e.sampleId && String(state.ctx?.strategy?.id) === e.strategyId) || { id: e.sampleId });
  }
  function applyTag(tag, { forceAdd = false } = {}) {
    const t = cleanTag(tag);
    if (!t || isAiTag(t)) return;
    rememberTag(t);
    const sel = selectedSamples(), allHave = !forceAdd && sel.length && sel.every(x => userTagsOf(x).includes(t));
    if (allHave) void saveTags((x, before) => before.filter(b => b !== t));
    else void saveTags((x, before) => before.includes(t) ? before : [...before, t]);
  }

  // One sample's change for the suggest button. K studies count the box on the frozen bars (server side, small reply).
  function suggestChange(family) {
    if (family !== 'candles') return (x, before) => { const add = suggestTags(x); return add.length ? mergeSuggestion(before, add, family) : null; };
    return async (x, before, e) => {
      const strategy = { research_object: 'candles', purpose: x.purpose || state.ctx?.strategy?.purpose };
      if (!candleBoxKey(x, strategy)) return null;
      const r = await root.fetch('/api/strategies/' + encodeURIComponent(e.strategyId) + '/samples/' + encodeURIComponent(e.sampleId) + '/candle-bars');
      const counts = await r.json();
      if (!r.ok) throw new Error(counts?.error || 'candle-bars ' + r.status);
      const add = suggestTags(x, { strategy, counts });
      return add.length ? mergeSuggestion(before, add, family) : null;
    };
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
    else if (act === 'tags') { state.tagPanel = !state.tagPanel; renderBar(); }
    else if (act === 'tag-new') applyTag(root.document?.getElementById('sampleTagNew')?.value, { forceAdd: true });
    else if (act === 'tag-suggest') void saveTags(suggestChange(curFamily()));
    else if (act === 'untag-filter') { state.tagFilter.clear(); rerender(); }
    else if (act === 'unfocus-label') { state.labelFocus = null; rerender(); }
  }
  function onBarClickTag(e) {
    const b = e.target.closest?.('[data-tag-apply]');
    if (b && !b.disabled) applyTag(b.dataset.tagApply);
    const f = e.target.closest?.('[data-tag-filter]');
    if (f) toggleFilter(f.dataset.tagFilter);
  }
  function toggleFilter(t) { if (state.tagFilter.has(t)) state.tagFilter.delete(t); else state.tagFilter.add(t); rerender(); }

  function rememberLabel(e) {
    const label = e.target.closest?.('[data-saved-label]');
    if (!label || (e.type === 'keydown' && e.key !== 'Enter')) return;
    state.labelFocus = { strategyId: String(label.dataset.savedStrategy || ''), sampleId: String(label.dataset.savedLabel || '') };
  }
  function bind() {
    const layer = root.document?.getElementById('savedSampleLayer');
    layer?.addEventListener('click', rememberLabel, true);
    layer?.addEventListener('keydown', rememberLabel, true);
    const bar = root.document?.getElementById('sampleBatchBar');
    bar?.addEventListener('click', onBarClick);
    bar?.addEventListener('click', onBarClickTag);
    bar?.addEventListener('keydown', e => { if (e.key === 'Enter' && e.target?.id === 'sampleTagNew') { e.preventDefault(); applyTag(e.target.value, { forceAdd: true }); } });
  }
  if (root.document?.readyState === 'loading') root.document.addEventListener('DOMContentLoaded', bind); else bind();
  // The list may already have been drawn before this file loaded.
  root.ResearchUI?.renderSamples?.();

  const api = { render, handleClick, groupByDay, collapseEvents, localDay, samplePath, strategyType, buildCopyText, suggestTags, tagsOf, userTagsOf, aiTagsOf, isAiTag, AI_SAMPLE_TAGS, cleanTag, tagKind, tagRows, allTags, rememberTag, deleteTag, visibleTags, PRESET_TAGS, PRESETS, tagFamily, isAutoKind, isKCount, kCountTag, countBarsInBox, candleBoxKey, mergeSuggestion, suggestLabel, suggestChange, _state: state };
  root.SampleBatch = api;
  if (typeof module !== 'undefined') module.exports = api;
})(typeof window === 'undefined' ? globalThis : window);
