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

function renderProgress() {
  const q = state.queue;
  $('progress').textContent = `${q.date}　已标 ${q.done} / ${q.total}　当前第 ${state.pos + 1} 条`;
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
  if (!items.length) { $('empty').textContent = '今天的队列为空'; return; }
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
    state.queue.done = res.status.done;
    if (state.queue.done >= state.queue.total) status('今天的复核已全部完成，辛苦了！');
    await show(nextUnlabeled(state.queue.items.indexOf(it)));
  } catch (e) { status('保存失败：' + e.message); }
  finally { state.busy = false; }
}

async function undo() {
  if (state.busy) return;
  state.busy = true;
  try {
    const res = await api('/api/aesthetic/undo', {});
    await loadQueue();
    const i = state.queue.items.findIndex(x => x.id === res.undone);
    await show(i >= 0 ? i : state.pos);
    status(res.undone ? '已撤销上一条标注' : '没有可撤销的标注');
  } catch (e) { status('撤销失败：' + e.message); }
  finally { state.busy = false; }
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
  else if (b.id === 'revealBtn') show(state.pos, true);
});

(async () => {
  try {
    await loadQueue();
    await show(nextUnlabeled(-1));
  } catch (e) { status('队列准备失败：' + e.message); }
})();
