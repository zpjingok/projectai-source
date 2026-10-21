'use strict';
const MA_COLORS = {3: '#6D7C95', 5: '#3699B5', 10: '#000000', 20: '#E52DB7', 35: '#FF5400', 50: '#C9DDC5', 60: '#2D871B', 120: '#D2D2F4', 168: '#5252EA'};
const LABEL_TEXT = {like: '像', dislike: '不像', unsure: '不确定'};
const $ = id => document.getElementById(id);
const state = {queue: null, pos: 0, chart: null, view: null, reasonOpen: false, busy: false, seq: 0};

function status(text) { $('status').textContent = text || ''; }

async function api(path, body) {
  const opt = body === undefined ? {} : {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body)};
  const res = await fetch(path, opt);
  const data = await res.json();
  if (!res.ok) throw new Error(data.error || res.statusText);
  return data;
}

function applyStatus(status) {
  ['done', 'total', 'can_extend', 'no_more', 'today_done', 'today_total', 'batch', 'extend_size', 'model_eval'].forEach(key => {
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
    const ev = q.model_eval;
    if (ev && ev.status === 'ready') {
      const acc = (ev.accuracy * 100).toFixed(1);
      const like = (ev.like_recall * 100).toFixed(1);
      const dislike = (ev.dislike_recall * 100).toFixed(1);
      statNode.textContent = `模型水平：已学 ${ev.n_eval} 条｜真实准确率 ${acc}%（好形态认出率 ${like}%，劣质排除率 ${dislike}%）`;
      statNode.hidden = false;
    } else if (ev && ev.status === 'prior') {
      statNode.textContent = `模型水平：先验冷启动中（累计 ${ev.n_eval || 0} 条）`;
      statNode.hidden = false;
    } else {
      statNode.hidden = true;
    }
  }
  const btn = $('extendBtn');
  const note = $('batchNote');
  if (btn) {
    btn.hidden = !q.can_extend;
    btn.textContent = `再复核 ${q.extend_size || 50} 个`;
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
  const {s_period: slow, cross_period: fast} = view.item;
  Object.entries(view.ma).forEach(([p, pts]) => {
    const period = Number(p);
    const focus = period === slow || (fast != null && period === fast);
    const trend = view.trend_periods.includes(period);
    const s = chart.addSeries(L.LineSeries, {
      color: MA_COLORS[period], lineWidth: focus ? 4 : trend ? 2 : 1,
      priceLineVisible: false, lastValueVisible: false, crosshairMarkerVisible: false,
    });
    s.setData(pts);
    if (!focus && !trend) s.applyOptions({color: MA_COLORS[period] + '55'});
  });
  const up = view.item.direction === 'long';
  L.createSeriesMarkers(candle, [{time: view.decision_time, position: up ? 'belowBar' : 'aboveBar', color: '#d64b4b', shape: up ? 'arrowUp' : 'arrowDown', text: '决策柱'}]);
  const idx = view.bars.findIndex(b => b.time === view.decision_time);
  const to = view.revealed ? view.bars.length + 4 : idx + 4;
  chart.timeScale().setVisibleLogicalRange({from: Math.max(0, idx - 150), to});
  state.chart = chart;
  $('empty').hidden = true;
}

function renderMeta(view) {
  const it = view.item;
  const {s_period: slow, cross_period: fast} = it;
  $('meta').innerHTML = `
    <div><span class="tag">${it.contract_id.split(':').pop()}</span><span class="tag">${it.timeframe}</span><span class="tag ${it.direction === 'long' ? 'direction-long' : 'direction-short'}">${it.direction === 'long' ? '多头' : '空头'}</span></div>
    <div><span class="s-line-summary">S 线：MA${slow}；</span>${fast != null ? `近期 MA${fast} 顺势交叉 MA${slow}` : '近期没有更短均线交叉'}</div>
    <div>顺势的较长均线：${view.trend_periods.length ? view.trend_periods.map(p => 'MA' + p).join('、') : '无'}</div>
    <div>当前标注：${it.label ? LABEL_TEXT[it.label] + (it.reason ? '（' + it.reason + '）' : '') : '未标'}</div>`;
  const shown = [...(fast != null ? [fast] : []), slow, ...view.trend_periods];
  $('legend').innerHTML = shown.map(p => `<span style="color:${MA_COLORS[p]}">━ MA${p}</span>`).join('');
  document.querySelectorAll('[data-label]').forEach(b => b.classList.toggle('chosen', b.dataset.label === it.label));
  $('revealBtn').disabled = !view.can_reveal || view.revealed;
}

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
  try {
    const view = await api(`/api/aesthetic/item/${it.id}?date=${state.queue.date}${reveal ? '&reveal=1' : ''}`);
    if (seq !== state.seq) return;
    state.view = view;
    drawChart(view);
    renderMeta(view);
    status('');
  } catch (e) { status('读取失败：' + e.message); }
}

async function loadQueue() {
  state.queue = await api('/api/aesthetic/queue');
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
      await show(nextUnlabeled(-1));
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
  const size = state.queue.extend_size || 50;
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
      await show(nextUnlabeled(-1));
      status('');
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
