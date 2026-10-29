'use strict';
const MA_COLORS = {3: '#6D7C95', 5: '#3699B5', 10: '#000000', 20: '#E52DB7', 25: '#c45ad7', 35: '#FF5400', 50: '#C9DDC5', 60: '#2D871B', 120: '#D2D2F4', 168: '#5252EA'};
const LABEL_TEXT = {like: '均线像', dislike: '均线不像', unsure: '均线不确定'};
const $ = id => document.getElementById(id);
const route = new URLSearchParams(location.search);
const routeDate = route.get('date');
const routeBatch = route.get('batch');
const routeItem = route.get('item');
const routeResumeNext = route.get('resume') === 'next';
const state = {queue: null, pos: 0, chart: null, candle: null, view: null, reasonOpen: false, busy: false, seq: 0, resumeNext: routeResumeNext, resumeSourceItem: route.get('item')};

function status(text) { $('status').textContent = text || ''; }

async function api(path, body) {
  const opt = body === undefined ? {} : {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body)};
  const res = await fetch(path, opt);
  const data = await res.json();
  if (!res.ok) throw new Error(data.error || res.statusText);
  return data;
}

function applyStatus(status) {
  ['done', 'total', 'can_extend', 'no_more', 'today_done', 'today_total', 'batch', 'extend_size', 'model_eval', 'batch_model', 'latest_model'].forEach(key => {
    if (status && Object.prototype.hasOwnProperty.call(status, key)) state.queue[key] = status[key];
  });
}

function renderProgress() {
  const q = state.queue;
  if (!q) return;
  const shown = q.total ? `　当前第 ${state.pos + 1} 条` : '';
  const cum = q.today_total > q.total ? `　今天累计 ${q.today_done}` : '';
  $('progress').textContent = `${q.date}　第 ${q.batch || 1} 批　已标 ${q.done} / ${q.total}${shown}${cum}`;
  const statNode = $('modelStat');
  if (statNode) {
    const latest = q.latest_model || {eval: q.model_eval};
    const frozen = q.batch_model || null;
    const describe = (label, model) => {
      const ev = model?.eval || model?.model_eval;
      const version = model?.version || model?.model_version || model?.label_version;
      if (ev?.status === 'ready' && Number.isFinite(Number(ev.accuracy))) {
        return `${label}${version ? ' v' + version : ''}：历史行级交叉验证 ${((Number(ev.accuracy))*100).toFixed(1)}%（${ev.n_eval ?? '—'} 条）`;
      }
      if (ev?.status === 'prior') return `${label}${version ? ' v' + version : ''}：先验冷启动（${ev.n_eval ?? 0} 条）`;
      return `${label}${version ? ' v' + version : ''}：评估未提供`;
    };
    const rows = [];
    if (frozen) rows.push(describe('本批冻结模型', frozen));
    if (latest && (latest.eval || latest.model_eval || latest.version || latest.model_version)) rows.push(describe('最新模型', latest));
    statNode.textContent = rows.join(' ｜ ') + (rows.length ? '｜准确率不代表交易胜率' : '');
    statNode.hidden = rows.length === 0;
  }
  const btn = $('extendBtn');
  const note = $('batchNote');
  if (btn) {
    btn.hidden = !q.can_extend;
    btn.textContent = `再复核 ${q.extend_size || 100} 个`;
  }
  if (note) {
    if (q.can_extend) note.textContent = '这一批已复核完。';
    else if (q.no_more) note.textContent = q.total ? '这一批已复核完，今天没有更多可复核的候选。' : '今天没有更多可复核的候选。';
    else note.textContent = '';
  }
}

function renderReasons() {
  $('reasons').innerHTML = state.queue.reasons.map((r, i) => `<button type="button" data-reason="${r}"><kbd>${i + 1}</kbd>${r}</button>`).join('');
}

function setReasonOpen(open) {
  state.reasonOpen = open;
  $('reasons').classList.toggle('open', open);
}

function drawChart(view) {
  if (state.chart) { state.chart.remove(); state.chart = null; }
  const L = window.LightweightCharts;
  const node = $('chart');
  const chart = L.createChart(node, {
    layout: {background: {color: '#fff'}, textColor: '#738196'},
    grid: {vertLines: {visible: false}, horzLines: {visible: false}},
    timeScale: {timeVisible: true, secondsVisible: false, rightOffset: 4, fixRightEdge: !view.revealed},
    autoSize: true,
  });
  const candle = chart.addSeries(L.CandlestickSeries, {upColor: '#fff', downColor: '#171b22', borderUpColor: '#d64b4b', borderDownColor: '#171b22', wickUpColor: '#d64b4b', wickDownColor: '#171b22'});
  candle.setData(view.bars);
  const roles = view.roles || {};
  const slow = Number(roles.s_period ?? view.item.s_period), fast = roles.cross_period ?? view.item.cross_period;
  const trendPeriods = Array.isArray(roles.trend_periods) ? roles.trend_periods.map(Number) : (view.trend_periods || []).map(Number);
  const machinePoints = Array.isArray(view.machine_ma_points) ? view.machine_ma_points : [];
  const configured = (view.display_ma_config || view.ma_config)?.mas || [];
  const rolePeriods = new Set([slow, ...(fast == null ? [] : [Number(fast)]), ...trendPeriods]);
  Object.entries(view.ma).forEach(([p, pts]) => {
    const period = Number(p);
    const focus = rolePeriods.has(period);
    const trend = trendPeriods.includes(period);
    const cfg = configured.find(x => Number(x.period) === period);
    const s = chart.addSeries(L.LineSeries, {
      color: cfg?.color || MA_COLORS[period] || '#805ad5', lineWidth: focus ? 4 : trend ? 2 : 1,
      priceLineVisible: false, lastValueVisible: false, crosshairMarkerVisible: false,
    });
    s.setData(pts);
    if (!focus && !trend) s.applyOptions({color: (cfg?.color || MA_COLORS[period] || '#805ad5') + '55'});
  });
  const up = view.item.direction === 'long';
  L.createSeriesMarkers(candle, [{time: view.decision_time, position: up ? 'belowBar' : 'aboveBar', color: '#d64b4b', shape: up ? 'arrowUp' : 'arrowDown', text: '决策柱'}]);
  if (machinePoints.length) {
    const known = new Set(Object.keys(view.ma || {}).map(Number));
    machinePoints.forEach(entry => {
      const period = Number(entry.period); if (!Array.isArray(entry.points)) return;
      if (known.has(period)) return;
      const cfg = configured.find(x => Number(x.period) === period);
      const line = chart.addSeries(L.LineSeries, {color: cfg?.color || MA_COLORS[period] || '#805ad5', lineWidth: rolePeriods.has(period) ? 4 : 2, priceLineVisible:false,lastValueVisible:false,crosshairMarkerVisible:false});
      line.setData(entry.points);
    });
  }
  const idx = view.bars.findIndex(b => b.time === view.decision_time);
  const to = view.revealed ? view.bars.length + 4 : idx + 4;
  chart.timeScale().setVisibleLogicalRange({from: Math.max(0, idx - 150), to});
  state.chart = chart;
  state.candle = candle;
  chart.timeScale().subscribeVisibleLogicalRangeChange?.(() => renderKMatchOverlay(view));
  requestAnimationFrame(() => renderKMatchOverlay(view));
  $('empty').hidden = true;
}

function renderKMatchOverlay(view) {
  const svg = $('kMatchOverlay');
  if (!svg) return;
  const diagnostic = view?.current_diagnostic;
  const match = diagnostic ? diagnostic.k_match : view?.k_match;
  const score = Number(diagnostic ? diagnostic.k_similarity : (match?.similarity ?? match?.score));
  if (!state.chart) { svg.innerHTML = ''; return; }
  const width = svg.clientWidth, height = svg.clientHeight, scale = state.chart.timeScale();
  svg.setAttribute('viewBox', `0 0 ${width} ${height}`);
  let markup = '';
  const drawBox = (box, css, label, title) => {
    if (!box || box.start_time == null || box.end_time == null) return;
    const x1 = scale.timeToCoordinate(box.start_time), x2 = scale.timeToCoordinate(box.end_time);
    if (x1 == null || x2 == null) return;
    const rows = (view.bars || []).filter(bar => Number(bar.time) >= Number(box.start_time) && Number(bar.time) <= Number(box.end_time));
    const low = Number.isFinite(Number(box.low)) ? Number(box.low) : Math.min(...rows.map(row => Number(row.low)).filter(Number.isFinite));
    const high = Number.isFinite(Number(box.high)) ? Number(box.high) : Math.max(...rows.map(row => Number(row.high)).filter(Number.isFinite));
    if (!Number.isFinite(low) || !Number.isFinite(high)) return;
    const y1 = state.candle?.priceToCoordinate?.(high), y2 = state.candle?.priceToCoordinate?.(low);
    if (y1 == null || y2 == null) return;
    const x = Math.min(Number(x1), Number(x2)), right = Math.max(Number(x1), Number(x2));
    const y = Math.min(Number(y1), Number(y2)), bottom = Math.max(Number(y1), Number(y2));
    // The current decision bar is at the right edge. Keep its label inside
    // the chart so the direction text remains readable.
    const labelAtEnd = x > width / 2;
    const labelX = labelAtEnd ? Math.min(width - 6, right) : Math.max(6, x + 5);
    markup += `<rect class="${css}" x="${x}" y="${y}" width="${Math.max(4,right-x)}" height="${Math.max(4,bottom-y)}"><title>${title}</title></rect><text class="k-match-text ${css}-text" text-anchor="${labelAtEnd ? 'end' : 'start'}" x="${labelX}" y="${Math.max(14,y-5)}">${label}</text>`;
  };
  const direction = diagnostic ? diagnostic.k_direction : view?.k_direction;
  const shownScore = direction?.status === 'opposite_direction' ? Number(direction.opposite_similarity) : score;
  if (match && Number.isFinite(shownScore) && shownScore >= 0.65) {
    const css = direction?.status === 'same_direction' ? 'k-direction-same' : direction?.status === 'opposite_direction' ? 'k-direction-opposite' : 'k-direction-unclear';
    const state = direction?.status === 'same_direction' ? '同向配合' : direction?.status === 'opposite_direction' ? '反向' : '方向不明确';
    drawBox(match, css, `K形状 ${Math.round(shownScore*100)}% · ${state}`, `${state}的形态相似度 ${Math.round(shownScore*100)}%；形态相似度不是成功概率`);
  }
  const human = view.review_annotations?.entry_candles || view.review_annotations?.annotations?.entry_candles;
  if (human) drawBox(human, 'human-entry-frame', '人工入场K线标记', '人工复核标记');
  svg.innerHTML = markup;
}

function renderMeta(view) {
  const it = view.item;
  const role = view.roles || {};
  const slow = Number(role.s_period ?? it.s_period), fast = role.cross_period ?? it.cross_period;
  const trends = Array.isArray(role.trend_periods) ? role.trend_periods : (view.trend_periods || []);
  const diagnostic = view.current_diagnostic;
  const match = diagnostic ? diagnostic.k_match : view.k_match;
  const score = Number(diagnostic ? diagnostic.k_similarity : (match?.similarity ?? match?.score));
  const direction = diagnostic ? diagnostic.k_direction : (view.k_direction || it.k_direction);
  const directionStatus = direction?.status;
  const directionLabel = directionStatus === 'same_direction' ? '同向配合'
    : directionStatus === 'opposite_direction' ? '反向' : directionStatus === 'unclear' ? '不明确'
    : '不可用';
  const pct = value => value != null && Number.isFinite(Number(value)) ? `${Math.round(Number(value) * 100)}%` : '—';
  const reasonText = direction?.reason === 'no_typical_shape' ? '没有明显典型形态'
    : direction?.reason === 'direction_margin_below_threshold' ? '同向与反向差异不足'
    : direction?.reason ? '方向诊断不可用' : '';
  const directionTitle = direction ? `阈值为研究默认值，未经效果校准；同向模板 ${direction.same_template_id || '无'}；反向模板 ${direction.opposite_template_id || '无'}；窗口 ${direction.bars || '未知'} 根 ${direction.start_time ?? '?'}–${direction.end_time ?? '?'}；版本 ${direction.template_version || '未知'}；来源 ${direction.provenance || '未知'}${reasonText ? '；原因 '+reasonText : ''}` : '';
  const kDirectionText = direction
    ? `<div class="k-direction-${directionStatus === 'same_direction' ? 'same' : directionStatus === 'opposite_direction' ? 'opposite' : 'unclear'}" title="${escapeHtml(directionTitle)}">K线方向：${directionLabel}（请求${direction.requested_direction === 'long' ? '做多' : direction.requested_direction === 'short' ? '做空' : '方向未知'}；同向 ${pct(direction.same_similarity)}，反向 ${pct(direction.opposite_similarity)}；差值 ${pct(direction.margin)}）</div><div class="muted">形状相似度不是成功概率；方向阈值尚未经效果校准</div>`
    : '<div>K线方向：暂无诊断</div>';
  const provenanceNote = diagnostic?.differs_from_frozen
    ? `<div title="当前诊断的K窗口可能与队列冻结结果不同">当前K线框与方向诊断使用新模板窗口；历史冻结相似度 ${pct(view.k_similarity)}（${escapeHtml(view.k_template_version || '版本未知')}）仍保留</div>` : '';
  $('meta').innerHTML = `
    <div><span class="tag">${it.contract_id.split(':').pop()}</span><span class="tag">${it.timeframe}</span><span class="tag ${it.direction === 'long' ? 'direction-long' : 'direction-short'}">${it.direction === 'long' ? '多头' : '空头'}</span></div>
    <div><span class="s-line-summary">S 线：${Number.isFinite(slow)?'MA'+slow:'未识别'}；</span>${fast != null ? `近期 MA${fast} 顺势交叉 MA${slow}` : '近期没有更短均线交叉'}</div>
    <div>顺势的较长均线：${trends.length ? trends.map(p => 'MA' + p).join('、') : '无'}</div>
    <div>当前标注：${it.label ? LABEL_TEXT[it.label] + (it.reason ? '（' + it.reason + '）' : '') : '未标'}</div>
    <div class="muted">上方按钮只评价均线，K线方向单独诊断</div>
    ${kDirectionText}${provenanceNote}`;
  const shown = [...new Set([...(fast != null ? [Number(fast)] : []), ...(Number.isFinite(slow)?[slow]:[]), ...trends.map(Number)])];
  $('legend').innerHTML = shown.map(p => `<span style="color:${MA_COLORS[p]}">━ MA${p}</span>`).join('');
  document.querySelectorAll('[data-label]').forEach(b => b.classList.toggle('chosen', b.dataset.label === it.label));
  $('revealBtn').disabled = !view.can_reveal || view.revealed;
}

function escapeHtml(value) { return String(value).replace(/[&<>"']/g, char => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[char])); }

async function show(pos, reveal = false) {
  const items = state.queue.items;
  if (!items.length) {
    $('empty').hidden = false;
    $('empty').textContent = state.queue.no_more ? '今天没有更多可复核的候选' : '今天的队列为空';
    renderProgress();
    return;
  }
  state.pos = Math.max(0, Math.min(items.length - 1, pos));
  setReasonOpen(false);
  $('note').value = '';
  renderProgress();
  const it = items[state.pos];
  const seq = ++state.seq;
  state.view = null;
    $('kMatchOverlay').innerHTML = '';
  try {
    const view = await api(`/api/aesthetic/item/${encodeURIComponent(it.id)}?date=${encodeURIComponent(state.queue.date)}&batch=${encodeURIComponent(state.queue.batch || 1)}${reveal ? '&reveal=1' : ''}`);
    if (seq !== state.seq) return;
    state.view = view;
    renderCaptureButton(view);
    drawChart(view);
    renderMeta(view);
    status('');
  } catch (e) { status('读取失败：' + e.message); }
}


function renderCaptureButton(view) {
  const button = $('captureReviewBtn');
  if (button) button.disabled = !state.view;
}

async function openCaptureReview() {
  const item = state.queue?.items?.[state.pos], view = state.view;
  if (!item || !view || state.busy) return;
  const popup = window.open('about:blank', '_blank');
  state.busy = true;
  try {
    const body = {date: state.queue.date, batch: Number(state.queue.batch || 1), candidate_id: item.id};
    const result = await api('/api/aesthetic/captures', body);
    const ref = result.capture_ref || result.capture?.capture_ref;
    if (!ref) throw new Error('服务未返回 capture_ref');
    const url = '/?aesthetic_capture=' + encodeURIComponent(ref);
    if (popup) popup.location = url;
    else window.location.assign(url);
  } catch (error) {
    popup?.close();
    status('打开复核失败：' + error.message);
  } finally { state.busy = false; }
}

async function loadQueue() {
  const params = new URLSearchParams(); if(routeDate)params.set('date',routeDate); if(routeBatch)params.set('batch',routeBatch);
  state.queue = await api('/api/aesthetic/queue' + (params.size ? '?' + params.toString() : ''));
  renderReasons();
}

function nextUnlabeled(from) {
  const items = state.queue.items;
  for (let k = 1; k <= items.length; k++) {
    const i = (from + k) % items.length;
    if (!items[i].label) return i;
  }
  return Math.min(from + 1, items.length - 1);
}

function resumeNextUnlabeled() {
  if (!state.resumeNext || !state.resumeSourceItem || !state.queue?.items?.length) return -1;
  const sourceIndex = state.queue.items.findIndex(item => String(item.id) === String(state.resumeSourceItem));
  if (sourceIndex < 0) return -1;
  for (let step = 1; step < state.queue.items.length; step++) {
    const index = sourceIndex + step;
    if (index >= state.queue.items.length) break;
    if (!state.queue.items[index].label) return index;
  }
  return -1;
}

async function label(value, reason = null) {
  if (state.busy || !state.view) return;
  state.busy = true;
  try {
    const it = state.queue.items.find(x => x.id === state.view.item.id);
    const res = await api('/api/aesthetic/labels', {date: state.queue.date, id: it.id, label: value, reason, note: $('note').value});
    it.label = value; it.reason = reason;
    const switched = res.status.batch !== state.queue.batch;
    applyStatus(res.status);
    if (switched) {
      await loadQueue();
      const resumeTarget = resumeNextUnlabeled();
      const targetIndex = routeItem ? state.queue.items.findIndex(item => String(item.id) === routeItem) : -1;
      await show(resumeTarget >= 0 ? resumeTarget : targetIndex >= 0 ? targetIndex : nextUnlabeled(-1));
      state.resumeNext = false;
      status(`第 ${state.queue.batch} 批还没复核完，先继续这一批`);
      return;
    }
    await show(nextUnlabeled(state.queue.items.indexOf(it)));
  } catch (e) { status('保存失败：' + e.message); }
  finally { state.busy = false; }
}

async function undo() {
  if (state.busy) return;
  state.busy = true;
  try {
    const res = await api('/api/aesthetic/undo', {});
    const previous = state.queue.batch;
    await loadQueue();
    const i = state.queue.items.findIndex(x => x.id === res.undone);
    await show(i >= 0 ? i : state.pos);
    if (!res.undone) status('没有可撤销的标注');
    else if (state.queue.batch !== previous) status(`已撤销上一条标注，回到第 ${state.queue.batch} 批`);
    else status('已撤销上一条标注');
  } catch (e) { status('撤销失败：' + e.message); }
  finally { state.busy = false; }
}

async function extendBatch() {
  const btn = $('extendBtn');
  if (state.busy || !state.queue?.can_extend || !btn || btn.disabled) return;
  const size = state.queue.extend_size || 100;
  btn.disabled = true;
  let accepted = false;
  try {
    accepted = window.confirm(`再抽 ${size} 个？抽出来就会固定成这一批，没标完之前不会开始下一批。`);
    if (!accepted) return;
    state.busy = true;
    status('正在准备下一批…');
    const res = await api('/api/aesthetic/queue/next', {date: state.queue.date});
    if (!res.created) {
      if (res.queue) state.queue = res.queue;
      else { state.queue.can_extend = false; state.queue.no_more = true; }
      renderReasons();
      renderProgress();
      status('今天没有更多可复核的候选');
      return;
    }
    state.queue = res.queue;
    renderReasons();
    await show(nextUnlabeled(-1));
    const short = state.queue.total < (state.queue.extend_size || size);
    status(short
      ? `已开始第 ${state.queue.batch} 批，共 ${state.queue.total} 个（能抽到的只剩这些）`
      : `已开始第 ${state.queue.batch} 批，共 ${state.queue.total} 个`);
  } catch (e) { status('下一批准备失败：' + e.message); }
  finally {
    state.busy = false;
    btn.disabled = false;
  }
}

$('captureReviewBtn')?.addEventListener('click', () => { void openCaptureReview(); });
document.addEventListener('keydown', e => {
  if (e.target === $('note') || e.metaKey || e.ctrlKey || e.altKey) return;
  const k = e.key;
  if (state.reasonOpen) {
    const n = Number(k);
    if (n >= 1 && n <= state.queue.reasons.length) { label('dislike', state.queue.reasons[n - 1]); return; }
    if (k === 'Escape' || k === '2') { setReasonOpen(false); return; }
    return;
  }
  if (k === '1') label('like');
  else if (k === '2') setReasonOpen(true);
  else if (k === '3') label('unsure');
  else if (k === 'u' || k === 'U') undo();
  else if ((k === 'r' || k === 'R') && state.view?.can_reveal) show(state.pos, true);
  else if (k === 'ArrowRight') show(state.pos + 1);
  else if (k === 'ArrowLeft') show(state.pos - 1);
});

document.addEventListener('click', e => {
  const b = e.target.closest('button');
  if (!b) return;
  if (b.dataset.label === 'dislike') setReasonOpen(!state.reasonOpen);
  else if (b.dataset.label) label(b.dataset.label);
  else if (b.dataset.reason) label('dislike', b.dataset.reason);
  else if (b.id === 'undoBtn') undo();
  else if (b.id === 'extendBtn') extendBatch();
  else if (b.id === 'revealBtn') show(state.pos, true);
  else if (b.id === 'retryInitBtn') initQueue();
});

async function initQueue() {
  $('progress').textContent = '正在准备今日队列…';
  status('');
  for (let attempt = 1; attempt <= 10; attempt++) {
    try {
      await loadQueue();
      const targetIndex = routeItem ? state.queue.items.findIndex(item => String(item.id) === routeItem) : -1;
      if (state.resumeNext) {
        const resumeIndex = resumeNextUnlabeled();
        state.resumeNext = false;
        if (resumeIndex >= 0) await show(resumeIndex);
        else { await show(targetIndex >= 0 ? targetIndex : nextUnlabeled(-1)); status('来源条目之后没有待标候选；本次没有自动开始新批。'); }
      } else { await show(targetIndex >= 0 ? targetIndex : nextUnlabeled(-1)); status(''); }
      return;
    } catch (e) {
      if (attempt < 10) {
        status(`队列准备中（第 ${attempt} 次尝试）…`);
        await new Promise(r => setTimeout(r, 2000));
      } else {
        $('progress').innerHTML = '<span style="color:#b5532a">队列载入未完成</span> <button id="retryInitBtn" type="button" style="margin-left:8px;padding:2px 8px;font-size:12px;cursor:pointer">重新尝试</button>';
        status('队列准备失败：' + e.message);
      }
    }
  }
}

initQueue();
