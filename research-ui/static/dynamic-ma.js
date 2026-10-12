/* Causal dynamic-MA view. Algorithm contract: dynamic-ma/v1.0. */
(() => {
  'use strict';

  const VERSION = 'dynamic-ma/v1.0';
  let cachedBars = null, cachedMetric = null, cachedMain = null, cachedAux = null, cachedResult = null;
  const parseFlag = value => {
    if (value === true || (typeof value === 'number' && value === 1)) return true;
    if (value === false || (typeof value === 'number' && value === 0)) return false;
    if (typeof value === 'string') {
      const v = value.trim().toLowerCase();
      if (v === 'true' || v === '1') return true;
      if (v === 'false' || v === '0') return false;
    }
    return null;
  };
  const finite = v => typeof v === 'number' && Number.isFinite(v);

  function rowInvalidReason(row) {
    if (!row || typeof row !== 'object') return 'invalid_row';
    const complete = parseFlag(row.is_complete);
    if (complete !== true) return complete === false ? 'incomplete' : 'unknown_quality';
    for (const key of ['gap_before', 'is_gap', 'conflict', 'has_conflict', 'source_conflict']) {
      if (!(key in row)) continue; // Legacy absence is retained; an explicit unknown is unsafe.
      const flag = parseFlag(row[key]);
      if (flag === null) return 'unknown_quality';
      if (flag === true) return key === 'gap_before' || key === 'is_gap' ? 'gap' : 'conflict';
    }
    if ('warmup_sufficient' in row) {
      const warm = parseFlag(row.warmup_sufficient);
      if (warm !== true) return warm === false ? 'warmup_false' : 'unknown_quality';
    }
    const prices = ['open','high','low','close'].map(k => row[k]);
    if (prices.some(v => !finite(v))) return 'invalid_ohlc';
    const [open, high, low, close] = prices;
    if (!(low <= Math.min(open, close) && Math.max(open, close) <= high)) return 'invalid_ohlc_shape';
    return null;
  }

  function compute({ bars, metric = 'diff1', mainPeriod = 5, auxPeriod = 20 } = {}) {
    if (!Array.isArray(bars)) throw new TypeError('bars must be an array');
    if (!['diff1', 'diff2', 'spread', 'spread_change'].includes(metric)) throw new TypeError('unsupported metric');
    for (const [name, value] of [['mainPeriod', mainPeriod], ['auxPeriod', auxPeriod]]) {
      if (!Number.isInteger(value) || value < 1 || value > 1000) throw new RangeError(`${name} must be an integer in 1..1000`);
    }
    const rows = bars.map((row, index) => ({ row, index, value: null, main: null, aux: null, reason: null }));
    const qMain = [], qAux = [], reasons = {};
    for (const item of rows) {
      const reason = rowInvalidReason(item.row);
      if (reason) {
        item.reason = reason;
        reasons[reason] = (reasons[reason] || 0) + 1;
        qMain.length = 0; qAux.length = 0;
        continue;
      }
      const close = Number(item.row.close);
      qMain.push(close); qAux.push(close);
      if (qMain.length > mainPeriod) qMain.shift();
      if (qAux.length > auxPeriod) qAux.shift();
      if (qMain.length === mainPeriod) item.main = qMain.reduce((a, b) => a + b, 0) / mainPeriod;
      if (qAux.length === auxPeriod) item.aux = qAux.reduce((a, b) => a + b, 0) / auxPeriod;
    }
    for (let i = 0; i < rows.length; i++) {
      const x = rows[i], prior = rows[i - 1], prior2 = rows[i - 2];
      if (x.reason) continue;
      if (metric === 'spread') {
        if (x.main != null && x.aux != null) x.value = x.main - x.aux;
      } else if (metric === 'diff1') {
        if (prior && !prior.reason && x.main != null && prior.main != null) x.value = x.main - prior.main;
      } else if (metric === 'diff2') {
        if (prior && prior2 && !prior.reason && !prior2.reason && x.main != null && prior.main != null && prior2.main != null) x.value = x.main - 2 * prior.main + prior2.main;
      } else if (metric === 'spread_change') {
        if (prior && !prior.reason && x.main != null && x.aux != null && prior.main != null && prior.aux != null) x.value = (x.main - x.aux) - (prior.main - prior.aux);
      }
    }
    return { version: VERSION, metric, mainPeriod, auxPeriod, points: rows.map(x => ({ time: x.row?.time, value: x.value, main: x.main, aux: x.aux, reason: x.reason })), reasons };
  }

  function render({ bars, chart, metric = 'diff1', mainPeriod = 5, auxPeriod = 20, direction = 'long', svg, statusNode, hoverTime = null, xOffset = 0 } = {}) {
    if (!svg) return null;
    let result;
    try {
      if (cachedBars === bars && cachedMetric === metric && cachedMain === mainPeriod && cachedAux === auxPeriod && cachedResult) result = cachedResult;
      else {
        result = compute({ bars, metric, mainPeriod, auxPeriod });
        cachedBars = bars; cachedMetric = metric; cachedMain = mainPeriod; cachedAux = auxPeriod; cachedResult = result;
      }
    } catch (error) {
      svg.innerHTML = '';
      if (statusNode) statusNode.textContent = `动态均线参数无效：${error.message}`;
      return { error: error.message, version: VERSION, points: [], reasons: {} };
    }
    if (!finite(xOffset)) {
      svg.innerHTML = '';
      if (statusNode) statusNode.textContent = '动态均线位置偏移必须是有效数字';
      return { error: 'xOffset must be finite', version: VERSION, points: [], reasons: {} };
    }
    if (svg.style) { svg.style.width = '100%'; if (!svg.style.height) svg.style.height = '140px'; }
    const width = Math.max(1, Math.round(svg.clientWidth || svg.parentElement?.clientWidth || 640));
    const height = Math.max(1, Math.round(svg.clientHeight || 140));
    svg.setAttribute('viewBox', `0 0 ${width} ${height}`);
    svg.setAttribute('preserveAspectRatio', 'none');
    const timeScale = chart?.timeScale?.();
    const visible = timeScale?.getVisibleRange?.() || null;
    const toX = time => {
      if (!timeScale?.timeToCoordinate || time == null) return null;
      const x = timeScale.timeToCoordinate(time);
      return finite(x) ? x + xOffset : null;
    };
    const visiblePoints = result.points.filter(p => p.time != null && (!visible || (p.time >= visible.from && p.time <= visible.to)));
    const values = visiblePoints.map(p => p.value).filter(finite);
    const min = values.length ? Math.min(...values) : -1;
    const max = values.length ? Math.max(...values) : 1;
    const pad = 12, innerHeight = Math.max(1, height - pad * 2);
    const span = max - min || Math.max(1, Math.abs(max) * 0.05);
    const y = value => pad + (max - value) / span * innerHeight;
    let d = '', paths = '';
    const flush = () => { if (d) { paths += `<path d="${d}" fill="none" stroke="#5b6de0" stroke-width="1.8" vector-effect="non-scaling-stroke"/>`; d = ''; } };
    for (const p of visiblePoints) {
      const x = toX(p.time);
      if (!finite(x) || !finite(p.value)) { flush(); continue; }
      d += (d ? 'L' : 'M') + x.toFixed(2) + ' ' + y(p.value).toFixed(2);
    }
    flush();
    const zeroY = min <= 0 && max >= 0 ? y(0) : null;
    if (zeroY != null) paths = `<line x1="0" x2="${width}" y1="${zeroY.toFixed(2)}" y2="${zeroY.toFixed(2)}" stroke="#aab3c2" stroke-dasharray="3 4"/>` + paths;
    const hoverX = toX(hoverTime);
    if (finite(hoverX)) paths += `<line x1="${hoverX.toFixed(2)}" x2="${hoverX.toFixed(2)}" y1="0" y2="${height}" stroke="#ed8a31" stroke-width="1.4" stroke-dasharray="4 3"/>`;
    svg.innerHTML = paths || '<text x="12" y="24" fill="#738196" font-size="12">当前可见区间没有可计算的动态均线</text>';
    if (statusNode) {
      const breaks = Object.entries(result.reasons).map(([key, count]) => `${key} ${count}`).join('、') || '无质量中断';
      const unit = metric === 'diff2' ? '价格/根²' : metric === 'spread' ? '价格' : '价格/根';
      statusNode.textContent = `${VERSION} · ${metric}（${unit}）· 主 MA${mainPeriod} / 辅 MA${auxPeriod} · 方向参考：${direction}（数值未按方向变号）· ${breaks}`;
    }
    return result;
  }

  const api = { VERSION, parseFlag, compute, render };
  if (typeof window !== 'undefined') window.ResearchDynamicMa = api;
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
})();
