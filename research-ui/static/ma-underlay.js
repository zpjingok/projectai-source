(function (root) {
  'use strict';

  const LINE_WIDTH = 4;
  const POINT_RADIUS = 4.5;
  let chartRef = null;
  let candleRef = null;
  let runsByKey = new Map();

  function finiteNumber(value) {
    if (value == null || (typeof value === 'string' && value.trim() === '')) return null;
    const number = Number(value);
    return Number.isFinite(number) ? number : null;
  }

  function isPositiveGap(value) {
    if (value === true) return true;
    if (typeof value === 'string' && ['true', 'yes'].includes(value.trim().toLowerCase())) return true;
    const number = finiteNumber(value);
    return number != null && number > 0;
  }

  function resolveColor(segment, maConfig) {
    if (typeof segment.color === 'string' && segment.color) return segment.color;
    const ma = (Array.isArray(maConfig) ? maConfig : []).find(item => Number(item.period) === Number(segment.period));
    return typeof ma?.color === 'string' && ma.color ? ma.color : '#3699B5';
  }

  function makeRuns(segments, maConfig, hiddenMa) {
    const hidden = hiddenMa && typeof hiddenMa.has === 'function'
      ? value => hiddenMa.has(value) || hiddenMa.has(String(value))
      : (() => {
        const values = new Set(Array.isArray(hiddenMa) ? hiddenMa.map(Number) : []);
        return value => values.has(value);
      })();
    const specs = [];
    for (const segment of Array.isArray(segments) ? segments : []) {
      if (!segment || segment.id == null || !Number.isInteger(Number(segment.period)) || hidden(Number(segment.period))) continue;
      const points = Array.isArray(segment.display_points) ? segment.display_points : [];
      const color = resolveColor(segment, maConfig);
      const rangeStart = finiteNumber(segment.start_time);
      const rangeEnd = finiteNumber(segment.end_time);
      let current = [];
      let index = 0;
      const flush = () => {
        if (!current.length) return;
        const data = current;
        const single = data.length === 1;
        specs.push({
          key: String(segment.id) + ':' + index + ':' + (single ? 'point' : 'line'),
          color,
          data,
          single,
        });
        index += 1;
        current = [];
      };
      for (const point of points) {
        const value = finiteNumber(point?.value);
        const time = finiteNumber(point?.time);
        if (isPositiveGap(point?.gap_before)) flush();
        if (time == null || value == null
          || (rangeStart != null && time < rangeStart)
          || (rangeEnd != null && time > rangeEnd)) {
          flush();
          continue;
        }
        current.push({ time: point.time, value });
      }
      flush();
    }
    return specs;
  }

  function optionsFor(spec, candle) {
    const options = {
      color: spec.color,
      lineWidth: LINE_WIDTH,
      lineVisible: !spec.single,
      pointMarkersVisible: spec.single,
      pointMarkersRadius: spec.single ? POINT_RADIUS : undefined,
      crosshairMarkerVisible: false,
      lastValueVisible: false,
      priceLineVisible: false,
      priceScaleId: 'right',
      autoscaleInfoProvider: () => null,
      title: '',
    };
    const candleOptions = candle?.options?.();
    if (candleOptions?.priceFormat) options.priceFormat = candleOptions.priceFormat;
    return options;
  }

  function removeEntry(chart, entry) {
    try { chart.removeSeries(entry.series); } catch (_) { /* The chart may already be disposed. */ }
  }

  function normalizeOrder(chart, candle, entries) {
    const ordered = [...entries.values()];
    ordered.forEach((entry, index) => entry.series.setSeriesOrder(index));
    if (candle && typeof candle.setSeriesOrder === 'function') candle.setSeriesOrder(ordered.length);
  }

  function clear(expectedChart) {
    if (expectedChart && chartRef && expectedChart !== chartRef) return;
    const chart = chartRef;
    if (chart) {
      for (const entry of runsByKey.values()) removeEntry(chart, entry);
      if (candleRef && typeof candleRef.setSeriesOrder === 'function') {
        try { candleRef.setSeriesOrder(0); } catch (_) { /* The chart may already be disposed. */ }
      }
    }
    chartRef = null;
    candleRef = null;
    runsByKey = new Map();
  }

  function sync({ chart, candle, segments, maConfig, hiddenMa } = {}) {
    if (!chart || !candle || !root.LightweightCharts?.LineSeries) {
      clear();
      return { runCount: 0, seriesCount: 0 };
    }
    if (chartRef && chartRef !== chart) clear(chartRef);
    chartRef = chart;
    candleRef = candle;

    const specs = makeRuns(segments, maConfig, hiddenMa);
    const wanted = new Map(specs.map(spec => [spec.key, spec]));
    const previousOrder = [...runsByKey.keys()];
    let orderChanged = false;
    for (const [key, entry] of runsByKey) {
      if (!wanted.has(key)) {
        removeEntry(chart, entry);
        runsByKey.delete(key);
        orderChanged = true;
      }
    }

    for (const spec of specs) {
      const signature = JSON.stringify([spec.color, spec.single, spec.data]);
      const existing = runsByKey.get(spec.key);
      if (existing && existing.signature === signature) continue;
      const options = optionsFor(spec, candle);
      if (existing) {
        existing.series.applyOptions(options);
        existing.series.setData(spec.data);
        existing.signature = signature;
      } else {
        const series = chart.addSeries(root.LightweightCharts.LineSeries, options);
        series.setData(spec.data);
        runsByKey.set(spec.key, { series, signature });
        orderChanged = true;
      }
    }
    const nextOrder = specs.map(spec => spec.key).filter(key => runsByKey.has(key));
    if (previousOrder.length !== nextOrder.length || previousOrder.some((key, index) => key !== nextOrder[index])) orderChanged = true;
    runsByKey = new Map(nextOrder.map(key => [key, runsByKey.get(key)]));
    if (orderChanged) normalizeOrder(chart, candle, runsByKey);
    return { runCount: specs.length, seriesCount: runsByKey.size };
  }

  root.ResearchMAUnderlay = { sync, clear };
})(typeof window === 'undefined' ? globalThis : window);
