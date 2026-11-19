(function (root) {
  'use strict';

  const TRIADS = [[5, 10, 20], [10, 20, 35], [20, 35, 60], [35, 60, 120]];
  const MA_PERIODS = [3, 5, 10, 20, 35, 50, 60, 120];
  const CARRIER_LADDER = [10, 20, 35, 60, 120];
  const MATRIX_TFS = ['1d', '240m', '120m', '60m', '30m', '15m', '10m', '5m'];

  const KIND_META = {
    STAGE3:  { label: '★S3合流',   pill: '🚀S3',       color: '#16a34a', bg: '#dcfce7', border: '#16a34a', text: '#14532d' },
    STATE_C: { label: '🔴三级减速', pill: '🔴三级减速', color: '#dc2626', bg: '#fee2e2', border: '#dc2626', text: '#7f1d1d' },
    STATE_B: { label: '🟠慢缓快冲', pill: '🟠慢缓快冲', color: '#d97706', bg: '#fef3c7', border: '#d97706', text: '#78350f' },
    STATE_A: { label: '🟢快缓慢升', pill: '🟢快缓',     color: '#059669', bg: '#d1fae5', border: '#059669', text: '#064e3b' },
    STAGE2:  { label: '🔵S2走廊',   pill: '',           color: '#3b82f6', bg: '#dbeafe', border: '#3b82f6', text: '#1e3a8a' },
    STAGE1:  { label: '🟢S1拉开',   pill: '',           color: '#10b981', bg: '#d1fae5', border: '#10b981', text: '#065f46' },
    NEUTRAL: { label: '⚪巡航/震荡', pill: '',           color: '#cbd5e1', bg: '#f1f5f9', border: '#94a3b8', text: '#475569' },
  };

  const state = {
    panelOpen: false,
    filter: 'ALL',
    hoverTime: null,
    lockedTime: null,
    verdict: '',
    matrixData: null,
    matrixLoading: false,
    matrixError: '',
    cachedKey: '',
    cachedTimeline: null,
  };

  const $ = id => (typeof document !== 'undefined' ? document.getElementById(id) : null);
  const esc = v => String(v ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

  function computeSma(closes, period) {
    const n = closes.length;
    const out = new Array(n).fill(NaN);
    if (n < period || period <= 0) return out;
    let s = 0;
    for (let i = 0; i < period; i++) s += closes[i];
    out[period - 1] = s / period;
    for (let i = period; i < n; i++) {
      s += closes[i] - closes[i - period];
      out[i] = s / period;
    }
    return out;
  }

  function computeEma(closes, period) {
    const n = closes.length;
    const out = new Array(n).fill(NaN);
    if (n < period || period <= 0) return out;
    const alpha = 2.0 / (period + 1.0);
    let s = 0;
    for (let i = 0; i < period; i++) s += closes[i];
    let prev = s / period;
    out[period - 1] = prev;
    for (let i = period; i < n; i++) {
      prev = alpha * closes[i] + (1.0 - alpha) * prev;
      out[i] = prev;
    }
    return out;
  }

  function computeAtr(bars, period = 14) {
    const n = bars.length;
    const out = new Array(n).fill(NaN);
    if (n === 0) return out;
    const trs = new Array(n);
    for (let i = 0; i < n; i++) {
      const h = Number(bars[i].high), l = Number(bars[i].low);
      if (i === 0) trs[i] = Math.max(h - l, 1e-9);
      else {
        const pc = Number(bars[i - 1].close);
        trs[i] = Math.max(h - l, Math.abs(h - pc), Math.abs(l - pc), 1e-9);
      }
    }
    if (n < period) {
      const avg = trs.reduce((a, b) => a + b, 0) / n;
      return out.fill(avg);
    }
    let s = 0;
    for (let i = 0; i < period; i++) s += trs[i];
    out[period - 1] = s / period;
    for (let i = period; i < n; i++) {
      s += trs[i] - trs[i - period];
      out[i] = s / period;
    }
    for (let i = 0; i < period - 1; i++) out[i] = out[period - 1];
    return out;
  }

  function evalTriadAt(closes, smas, emas, idx, triad) {
    const [f, m, s] = triad;
    if (idx < s + 5 || !Number.isFinite(smas[s][idx - 5]) || !Number.isFinite(emas[s][idx - 5])) {
      return { triad, side: 0, stage: 'INSUFFICIENT' };
    }
    const maF = smas[f], maM = smas[m], maS = smas[s], emaS = emas[s], ma3 = smas[3], ma5 = smas[5];
    const dmaS = maS[idx] - maS[idx - 1];
    const demaS = emaS[idx] - emaS[idx - 1];
    let side = 0;
    if (dmaS > 0 && demaS > 0 && maF[idx] > maS[idx]) side = 1;
    else if (dmaS < 0 && demaS < 0 && maF[idx] < maS[idx]) side = -1;
    else return { triad, side: 0, stage: 'NO_CARRIER' };

    for (let k = idx - 4; k <= idx; k++) {
      if (side * (maS[k] - maS[k - 1]) <= 0 || side * (emaS[k] - emaS[k - 1]) <= 0 || side * (maF[k] - maS[k]) <= 0) {
        return { triad, side, stage: 'CARRIER_WAVERING' };
      }
    }

    const dmaF = maF[idx] - maF[idx - 1];
    const dmaM = maM[idx] - maM[idx - 1];
    const dma3 = ma3[idx] - ma3[idx - 1];
    const dma5 = ma5[idx] - ma5[idx - 1];
    let hadPb5 = false, hadCorr12 = false;
    for (let k = idx - 5; k < idx; k++) {
      if (side * (maF[k] - maF[k - 1]) <= 0 || side * (maF[k] - maM[k]) <= 0) { hadPb5 = true; break; }
    }
    for (let k = Math.max(s, idx - 12); k < idx; k++) {
      if (side * (maF[k] - maM[k]) <= 0 && side * (maF[k] - maS[k]) > 0) { hadCorr12 = true; break; }
    }
    const inCorrNow = side * (maF[idx] - maM[idx]) <= 0 && side * (maF[idx] - maS[idx]) > 0;
    const fPulling = side * dmaF <= 0;
    const gapFmNow = side * (maF[idx] - maM[idx]);
    const gapFmPrev = side * (maF[idx - 1] - maM[idx - 1]);
    const gapMsNow = side * (maM[idx] - maS[idx]);
    const gapFsNow = side * (maF[idx] - maS[idx]);
    const gapFsPrev = side * (maF[idx - 1] - maS[idx - 1]);

    let stage = 'Stage2_MidPause';
    if (fPulling || inCorrNow) {
      if (inCorrNow && side * dmaF > 0 && side * dma3 > 0 && side * dma5 > 0 && side * (closes[idx] - maM[idx]) > 0) {
        stage = 'Stage3_Buy1_CorridorTurn';
      } else {
        stage = 'Stage2_CorridorPullback';
      }
    } else {
      const aligned5 = side * dma3 > 0 && side * dma5 > 0 && side * dmaF > 0 && side * dmaM > 0 && side * dmaS > 0;
      if (aligned5 && (hadPb5 || hadCorr12) && gapFmNow > gapFmPrev) {
        stage = 'Stage3_Buy2_ReCrossResume';
      } else if (aligned5 && gapFsNow > gapFsPrev && gapMsNow > 0) {
        stage = 'Stage1_ImpulseExpand';
      } else if (side * dmaF > 0 && side * dmaM > 0 && gapMsNow > 0) {
        stage = 'Stage4_CruiseOrbit';
      }
    }
    return { triad, side, stage };
  }

  function projectNextBar(closes, smas, atrs, idx, side, triad) {
    const [f, m, s] = triad;
    if (idx < s || side === 0) return null;
    const cNow = closes[idx];
    const atr = Math.max(atrs[idx] || 1e-9, 1e-9);
    const cDropF = closes[idx + 1 - f];
    const cDropS = closes[idx + 1 - s];
    const pKeepSmaF = cDropF;
    const pKeepEmaF = smas[f][idx];
    const pKeep = side > 0 ? Math.max(pKeepSmaF, pKeepEmaF) : Math.min(pKeepSmaF, pKeepEmaF);
    const pExpand = (s * cDropF - f * cDropS) / (s - f);
    const cushKeep = side * (cNow - pKeep) / atr;
    const cushExp = side * (cNow - pExpand) / atr;
    return {
      triadLabel: `${f}-${m}-${s}`,
      op: side > 0 ? '>' : '<',
      pKeep,
      pExpand,
      cushKeep,
      cushExp,
      atr,
    };
  }

  /**
   * 严格因果的逐 K 线动态状态时间轴分析器（零未来函数）
   */
  function analyzeSeriesTimeline(bars) {
    const n = Array.isArray(bars) ? bars.length : 0;
    if (n === 0) return { bars: [], smas: {}, byTime: new Map(), inflections: [] };

    const closes = bars.map(b => Number(b.close));
    const smas = {};
    const emas = {};
    for (const p of MA_PERIODS) {
      smas[p] = computeSma(closes, p);
      emas[p] = computeEma(closes, p);
    }
    const atrs = computeAtr(bars, 14);
    const out = new Array(n);
    const byTime = new Map();
    const inflections = [];

    const prio = [
      'Stage3_Buy1_CorridorTurn',
      'Stage3_Buy2_ReCrossResume',
      'Stage2_CorridorPullback',
      'Stage1_ImpulseExpand',
      'Stage4_CruiseOrbit',
      'Stage2_MidPause',
    ];

    for (let i = 0; i < n; i++) {
      const bar = bars[i];
      if (i < 35 || !Number.isFinite(smas[20][i - 2])) {
        const emptyRow = {
          index: i,
          time: bar.time,
          kind: 'NEUTRAL',
          side: 0,
          triad: [10, 20, 35],
          stage: 'INSUFFICIENT',
          nStar: 0,
          slopes: null,
          proj: null,
        };
        out[i] = emptyRow;
        byTime.set(String(bar.time), emptyRow);
        continue;
      }

      // 1. Evaluate all 4 triads
      const tRes = TRIADS.map(t => evalTriadAt(closes, smas, emas, i, t));
      let active = null;
      for (const stName of prio) {
        const hit = tRes.find(x => x.stage === stName);
        if (hit) { active = hit; break; }
      }
      if (!active) active = { triad: [10, 20, 35], side: 0, stage: 'NEUTRAL' };

      // Macro side fallback from MA20/MA35/MA60
      let side = active.side;
      if (side === 0) {
        for (const p of [35, 20, 60]) {
          if (!Number.isFinite(smas[p][i - 1]) || !Number.isFinite(emas[p][i - 1])) continue;
          const ds = smas[p][i] - smas[p][i - 1];
          const de = emas[p][i] - emas[p][i - 1];
          if (ds > 0 && de > 0) { side = 1; break; }
          if (ds < 0 && de < 0) { side = -1; break; }
        }
      }

      // 2. Penetration depth N*
      let nStar = 0;
      if (side !== 0) {
        for (const p of CARRIER_LADDER) {
          if (!Number.isFinite(smas[p][i - 1]) || !Number.isFinite(emas[p][i - 1])) continue;
          const ds = smas[p][i] - smas[p][i - 1];
          const de = emas[p][i] - emas[p][i - 1];
          if (side * ds > 0 && side * de > 0) nStar = p;
        }
      }

      // 3. MA10 x MA20 三类动态传导关系 (状态 A / 状态 B / 状态 C)
      const d3 = smas[3][i] - smas[3][i - 1];
      const d5 = smas[5][i] - smas[5][i - 1];
      const d10 = smas[10][i] - smas[10][i - 1];
      const d20 = smas[20][i] - smas[20][i - 1];
      const d10Prev = smas[10][i - 1] - smas[10][i - 2];
      const d20Prev = smas[20][i - 1] - smas[20][i - 2];
      const d2_10 = d10 - d10Prev;
      const d2_20 = d20 - d20Prev;
      const dEma20 = emas[20][i] - emas[20][i - 1];
      const g10_20 = smas[10][i] - smas[20][i];
      const g10_20Prev = smas[10][i - 1] - smas[20][i - 1];
      const dGap10_20 = side * (g10_20 - g10_20Prev);

      let maRelation = 'NEUTRAL';
      if (side !== 0 && side * g10_20 > 0) {
        // 状态 C: 多级逐级减缓传导 (MA5 掉头或 d3<d5 且 MA10/MA20 同步减缓 + 10-20 缩口)
        if ((side * d5 <= 0 || side * d3 < side * d5) && side * d2_10 < 0 && side * d2_20 < 0 && dGap10_20 < 0) {
          maRelation = 'STATE_C';
        }
        // 状态 B: 慢缓快冲 / MA20 减缓后再恢复涨势（待采样防最后一涨）
        else if (
          (side * d20 > 0 && side * d2_20 < 0 && side * d10 > side * d20) ||
          (side * d20 > 0 && side * d2_20 > 0 && dGap10_20 < 0 && (side * d10 < side * d20 || side * d3 < side * d5))
        ) {
          maRelation = 'STATE_B';
        }
        // 状态 A: 快缓慢升 (MA10 回调减缓, 但 MA20 与慢线稳步/加速上升且去退窗未损)
        else if ((side * d10 <= 0 || side * d2_10 < 0) && side * d20 > 0 && side * dEma20 > 0 && side * d2_20 >= 0) {
          maRelation = 'STATE_A';
        }
      }

      // 4. Determine display kind (priority: STAGE3 > STATE_C > STATE_B > STATE_A > STAGE2 > STAGE1 > NEUTRAL)
      let kind = 'NEUTRAL';
      if (active.stage === 'Stage3_Buy1_CorridorTurn' || active.stage === 'Stage3_Buy2_ReCrossResume') {
        kind = 'STAGE3';
      } else if (maRelation === 'STATE_C') {
        kind = 'STATE_C';
      } else if (maRelation === 'STATE_B') {
        kind = 'STATE_B';
      } else if (maRelation === 'STATE_A') {
        kind = 'STATE_A';
      } else if (active.stage === 'Stage2_CorridorPullback') {
        kind = 'STAGE2';
      } else if (active.stage === 'Stage1_ImpulseExpand') {
        kind = 'STAGE1';
      }

      const proj = projectNextBar(closes, smas, atrs, i, side, active.triad);
      const row = {
        index: i,
        time: bar.time,
        close: closes[i],
        kind,
        maRelation,
        side,
        triad: active.triad,
        stage: active.stage,
        nStar,
        slopes: { d3, d5, d10, d20, d2_10, d2_20, dGap10_20 },
        proj,
      };
      out[i] = row;
      byTime.set(String(bar.time), row);

      const prevKind = i > 0 ? out[i - 1].kind : 'NEUTRAL';
      if (['STAGE3', 'STATE_C', 'STATE_B', 'STATE_A'].includes(kind) && kind !== prevKind) {
        inflections.push(row);
      }
    }

    return { bars, smas, rows: out, byTime, inflections };
  }

  function ensureTimeline() {
    const ui = root.ResearchUI;
    const bars = ui?.mainBars?.() || [];
    if (!bars.length) {
      state.cachedKey = '';
      state.cachedTimeline = null;
      return null;
    }
    const key = `${ui.currentContractId?.() || ''}|${ui.currentTimeframe?.() || ''}|${bars.length}|${bars[bars.length - 1]?.time}`;
    if (state.cachedKey === key && state.cachedTimeline) return state.cachedTimeline;
    state.cachedKey = key;
    state.cachedTimeline = analyzeSeriesTimeline(bars);
    return state.cachedTimeline;
  }

  function isOverlayEnabled() {
    const cb = $('showDynamicStateOnChart');
    return !cb || cb.checked !== false;
  }

  function activeBarRow(tl) {
    if (!tl || !tl.rows.length) return null;
    const targetTime = state.lockedTime != null ? state.lockedTime : state.hoverTime;
    if (targetTime != null) {
      const hit = tl.byTime.get(String(targetTime));
      if (hit) return hit;
    }
    return tl.rows[tl.rows.length - 1];
  }

  function drawOverlay() {
    const svg = $('dynamicStateLayer');
    const ui = root.ResearchUI;
    const chart = ui?.mainChart?.();
    const candle = ui?.mainCandle?.();
    if (!svg || !chart || !candle || !isOverlayEnabled()) {
      if (svg) svg.innerHTML = '';
      renderBanner();
      return;
    }
    const tl = ensureTimeline();
    if (!tl || !tl.rows.length) {
      svg.innerHTML = '';
      renderBanner();
      return;
    }

    const ts = chart.timeScale();
    const w = svg.clientWidth || Number(ts.width?.()) || 0;
    const h = svg.clientHeight || 0;
    const plotW = Math.max(0, Math.min(w, Number(ts.width?.()) || w));
    const plotH = Math.max(0, Math.min(h, h - (Number(ts.height?.()) || 0)));
    if (plotW <= 0 || plotH <= 40) {
      svg.innerHTML = '';
      return;
    }
    svg.setAttribute('viewBox', `0 0 ${w} ${h}`);

    const barSpacing = Number(ts.options?.().barSpacing) || 6;
    const halfBar = Math.max(1, barSpacing / 2);
    const ribbonY = plotH - 5;
    const pillY = plotH - 22;

    let out = `<defs><clipPath id="dynPlotClip" clipPathUnits="userSpaceOnUse"><rect x="0" y="0" width="${plotW}" height="${plotH}"></rect></clipPath></defs><g clip-path="url(#dynPlotClip)">`;

    // 1. 4px continuous bottom status ribbon
    for (let i = 0; i < tl.rows.length; i++) {
      const r = tl.rows[i];
      const cx = ts.timeToCoordinate(r.time);
      if (cx == null || !Number.isFinite(Number(cx))) continue;
      const x = Number(cx);
      if (x + halfBar < 0 || x - halfBar > plotW) continue;
      const meta = KIND_META[r.kind] || KIND_META.NEUTRAL;
      out += `<rect x="${(x - halfBar).toFixed(1)}" y="${ribbonY}" width="${Math.max(1.5, barSpacing).toFixed(1)}" height="4" fill="${meta.color}" opacity="${r.kind === 'NEUTRAL' ? '0.45' : '0.92'}"></rect>`;
    }

    // 2. Bottom micro-pills on key state transitions (no overlapping, strictly bottom margin)
    let lastPillRight = -999;
    for (const r of tl.inflections) {
      const meta = KIND_META[r.kind];
      if (!meta || !meta.pill) continue;
      const cx = ts.timeToCoordinate(r.time);
      if (cx == null || !Number.isFinite(Number(cx))) continue;
      const xCenter = Number(cx);
      if (xCenter < 10 || xCenter > plotW - 10) continue;
      const pillW = meta.pill.length * 8 + 12;
      const px = Math.max(2, Math.min(plotW - pillW - 2, xCenter - pillW / 2));
      if (px < lastPillRight + 4) continue;
      lastPillRight = px + pillW;
      const isActive = state.lockedTime != null && String(state.lockedTime) === String(r.time);
      out += `<g class="dyn-pill${isActive ? ' active' : ''}" data-dyn-pill-time="${esc(r.time)}" tabindex="0" role="button" aria-label="${esc(meta.label)}"><title>${esc(meta.label)} · 点击锁定查看并采样</title><rect x="${px.toFixed(1)}" y="${pillY}" width="${pillW}" height="15" rx="3" fill="${meta.bg}" stroke="${meta.border}" stroke-width="${isActive ? '1.8' : '1'}"></rect><text x="${(px + pillW / 2).toFixed(1)}" y="${pillY + 10.5}" text-anchor="middle" fill="${meta.text}">${esc(meta.pill)}</text></g>`;
    }

    // 3. Active bar t: strictly LEFT-only triad highlight + ONLY t+1 short critical ticks (ZERO future occlusion!)
    const act = activeBarRow(tl);
    if (act && act.side !== 0) {
      const cxT = ts.timeToCoordinate(act.time);
      if (cxT != null && Number.isFinite(Number(cxT))) {
        const xT = Number(cxT);
        // Bottom marker tick at bar t
        out += `<line x1="${xT.toFixed(1)}" x2="${xT.toFixed(1)}" y1="${plotH - 12}" y2="${plotH}" stroke="#0f172a" stroke-width="1.5"></line>`;

        // Highlight active triad curves ONLY up to bar t (<= t, never right of t)
        const [f, m, s] = act.triad;
        const startIdx = Math.max(0, act.index - Math.max(30, s));
        const triadColors = { [f]: '#2563eb', [m]: '#d97706', [s]: '#dc2626' };
        for (const p of [f, m, s]) {
          const series = tl.smas[p];
          if (!series) continue;
          let d = '';
          for (let k = startIdx; k <= act.index; k++) {
            const val = series[k];
            if (!Number.isFinite(val)) continue;
            const px = ts.timeToCoordinate(tl.bars[k].time);
            const py = candle.priceToCoordinate(val);
            if (px == null || py == null || !Number.isFinite(Number(px)) || !Number.isFinite(Number(py))) continue;
            d += `${d ? 'L' : 'M'}${Number(px).toFixed(1)} ${Number(py).toFixed(1)}`;
          }
          if (d) {
            out += `<path d="${d}" fill="none" stroke="${triadColors[p]}" stroke-width="2" opacity="0.45" vector-effect="non-scaling-stroke"></path>`;
          }
        }

        // Next bar (t+1 ONLY) short critical close tick marks
        if (act.proj) {
          const nextBar = tl.bars[act.index + 1];
          const nextCx = nextBar ? ts.timeToCoordinate(nextBar.time) : null;
          const xNext = (nextCx != null && Number.isFinite(Number(nextCx))) ? Number(nextCx) : (xT + barSpacing);
          const tickHalf = Math.max(4, Math.min(8, barSpacing * 0.45));
          if (xNext >= 0 && xNext <= plotW) {
            const yKeep = candle.priceToCoordinate(act.proj.pKeep);
            if (yKeep != null && Number.isFinite(Number(yKeep))) {
              out += `<line x1="${(xNext - tickHalf).toFixed(1)}" x2="${(xNext + tickHalf).toFixed(1)}" y1="${Number(yKeep).toFixed(1)}" y2="${Number(yKeep).toFixed(1)}" stroke="#16a34a" stroke-width="2.2"><title>下一根保斜率临界价 ${act.proj.op} ${act.proj.pKeep.toFixed(2)}</title></line>`;
            }
            const yExp = candle.priceToCoordinate(act.proj.pExpand);
            if (yExp != null && Number.isFinite(Number(yExp))) {
              out += `<line x1="${(xNext - tickHalf).toFixed(1)}" x2="${(xNext + tickHalf).toFixed(1)}" y1="${Number(yExp).toFixed(1)}" y2="${Number(yExp).toFixed(1)}" stroke="#ea580c" stroke-width="2" stroke-dasharray="2 2"><title>下一根保扩口临界价 ${act.proj.op} ${act.proj.pExpand.toFixed(2)}</title></line>`;
            }
          }
        }
      }
    }

    svg.innerHTML = out + '</g>';
    renderBanner();
  }

  function renderBanner() {
    const el = $('dynamicStateBanner');
    if (!el) return;
    const mrBanner = $('modelReviewBanner');
    if (!isOverlayEnabled() || (mrBanner && !mrBanner.hidden && state.lockedTime == null)) {
      el.hidden = true;
      return;
    }
    const tl = ensureTimeline();
    const act = activeBarRow(tl);
    if (!act) {
      el.hidden = true;
      return;
    }

    const meta = KIND_META[act.kind] || KIND_META.NEUTRAL;
    const timeStr = root.ResearchUI?.timeLabel?.(act.time) || String(act.time);
    const dirTxt = act.side > 0 ? '🟢多' : (act.side < 0 ? '🔴空' : '⚪平');
    const sl = act.slopes;
    const slopeTxt = sl
      ? `d3:${sl.d3 >= 0 ? '+' : ''}${sl.d3.toFixed(1)} | d5:${sl.d5 >= 0 ? '+' : ''}${sl.d5.toFixed(1)} | d10:${sl.d10 >= 0 ? '+' : ''}${sl.d10.toFixed(1)} | d20:${sl.d20 >= 0 ? '+' : ''}${sl.d20.toFixed(1)}`
      : '—';
    const projTxt = act.proj
      ? `保斜 <code>${act.proj.op}${act.proj.pKeep.toFixed(1)}</code>(${act.proj.cushKeep >= 0 ? '+' : ''}${act.proj.cushKeep.toFixed(2)}ATR) · 保扩 <code>${act.proj.op}${act.proj.pExpand.toFixed(1)}</code>(${act.proj.cushExp >= 0 ? '+' : ''}${act.proj.cushExp.toFixed(2)}ATR)`
      : '无单边载体';

    const lockBtnTxt = state.lockedTime != null ? '✕ 解锁跟随' : '📌 锁定此K';
    const verdictBtn = (val, text) => `<button type="button" class="mr-banner-rate${state.verdict === val ? ' sel good' : ''}" data-dyn-verdict="${val}">${text}</button>`;

    el.hidden = false;
    el.innerHTML = `
      <div class="mr-banner-row mr-banner-top">
        <div class="mr-banner-info">
          <span class="dyn-badge" style="background:${meta.bg};color:${meta.text};border-color:${meta.border}">${esc(meta.label)}</span>
          <strong>${dirTxt} ${esc(timeStr)}</strong>
          <span class="mr-banner-meta">三线 <code>${act.triad.join('-')}</code> · 渗透 <code>N*=${act.nStar}</code> · ${esc(slopeTxt)}</span>
          <span class="mr-banner-trade">下一根: ${projTxt}</span>
        </div>
        <div class="mr-banner-nav">
          <button type="button" class="quiet-btn" id="dynLockToggleBtn">${lockBtnTxt}</button>
        </div>
      </div>
      <div class="mr-banner-row mr-banner-edit">
        <div class="mr-banner-rates">
          ${verdictBtn('benign', '👍 良性顺势')}
          ${verdictBtn('last_push', '⚠️ 慢缓快冲·最后一涨')}
          ${verdictBtn('danger_flat', '🛑 高危应退/空仓')}
        </div>
        <input id="dynNoteInput" class="mr-banner-note" type="text" placeholder="写一句看盘感觉（如：MA20刚恢复但10-20在收口）">
        <button type="button" class="primary-btn mr-banner-save" id="dynSaveSampleBtn">💾 存入样本</button>
      </div>
    `;
  }

  async function saveQuickSample() {
    const ui = root.ResearchUI;
    const tl = ensureTimeline();
    const act = activeBarRow(tl);
    if (!ui || !act) return;
    const evState = ui.evolutionEventState?.();
    if (evState?.dirty) {
      toast('右侧草稿有未保存修改，请先保存或清空后再一键存入');
      return;
    }
    if (!evState?.strategy) {
      const target = (evState?.strategies || []).find(s => s.id === 'STR-V2-0012') || evState?.strategies?.[0];
      if (!target) { toast('未找到可用策略目录'); return; }
      await ui.selectStrategy?.(target.id);
    }

    const verdictLabelMap = {
      benign: '良性顺势',
      last_push: '慢缓快冲-最后一涨',
      danger_flat: '高危应退-空仓',
    };
    const vTag = verdictLabelMap[state.verdict] || KIND_META[act.kind]?.label || '动态走势观察';
    const noteText = ($('dynNoteInput')?.value || '').trim();
    const dir = act.side < 0 ? 'short' : 'long';
    const outcome = state.verdict === 'last_push' || state.verdict === 'danger_flat' ? 'failure' : 'success';

    const dirEl = $('directionField');
    const outEl = $('outcomeField');
    const grpEl = $('metaGroups');
    const noteEl = $('sampleNote');
    if (dirEl) dirEl.value = dir;
    if (outEl) outEl.value = outcome;
    if (grpEl) grpEl.value = `MA10x20-${vTag},${act.triad.join('-')}`;
    if (noteEl) noteEl.value = noteText || `[${KIND_META[act.kind]?.label}] ${act.triad.join('-')} N*=${act.nStar}`;

    const st = ui.evolutionEventState?.();
    if (st?.draft) {
      st.draft.observation_time = act.time;
      if (st.strategy?.purpose === 'entry') st.draft.main_judgment_time = act.time;
    }
    const ok = await ui.saveSample?.();
    if (ok) {
      const inp = $('dynNoteInput');
      if (inp) inp.value = '';
      state.verdict = '';
    }
  }

  function toast(msg) {
    const el = $('toast');
    if (!el) return;
    el.textContent = msg;
    el.classList.add('show');
    clearTimeout(toast.t);
    toast.t = setTimeout(() => el.classList.remove('show'), 3200);
  }

  function renderMatrixPanel() {
    const el = $('dynamicMatrixPanel');
    if (!el || !state.panelOpen) return;

    const tl = ensureTimeline();
    const curRows = (tl?.inflections || []).slice().reverse().filter(r => state.filter === 'ALL' || r.kind === state.filter);

    const filterBtn = (k, txt) => `<button type="button" class="quiet-btn${state.filter === k ? ' active' : ''}" data-dyn-filter="${k}">${txt}</button>`;

    const curListHtml = curRows.length
      ? curRows.slice(0, 60).map(r => {
          const meta = KIND_META[r.kind] || KIND_META.NEUTRAL;
          const tStr = root.ResearchUI?.timeLabel?.(r.time) || String(r.time);
          const dir = r.side > 0 ? '多' : '空';
          return `<button type="button" class="dyn-inflection-row" data-dyn-jump="${esc(r.time)}">
            <span class="dyn-dot" style="background:${meta.color}"></span>
            <span class="dyn-row-time">${esc(tStr)}</span>
            <span class="dyn-row-tag">${esc(meta.label)}</span>
            <span class="dyn-row-meta">${dir} ${r.triad.join('-')}</span>
          </button>`;
        }).join('')
      : '<div class="empty-copy">当前图未检出匹配该筛选的状态拐点。</div>';

    let matrixHtml = '';
    if (state.matrixLoading) {
      matrixHtml = '<div class="empty-copy">正在加载全市场 15×9 矩阵…</div>';
    } else if (state.matrixError) {
      matrixHtml = `<div class="empty-copy">${esc(state.matrixError)}</div>`;
    } else if (state.matrixData?.matrix) {
      const syms = state.matrixData.symbols || [];
      matrixHtml = `<div class="dyn-grid-wrap"><table class="dyn-grid-table"><thead><tr><th>品种</th>${MATRIX_TFS.map(tf => `<th>${tf}</th>`).join('')}</tr></thead><tbody>` +
        syms.map(sym => {
          const shortSym = sym.replace(/^KQ\.i@/, '').split('.').pop();
          const row = state.matrixData.matrix[sym] || {};
          const cells = MATRIX_TFS.map(tf => {
            const c = row[tf] || {};
            if (c.status !== 'OK') return '<td>—</td>';
            const st = String(c.stage || '');
            let cls = 'neu', txt = '·';
            if (st.includes('Stage3')) { cls = 's3'; txt = c.side === 'LONG' ? '多★' : '空★'; }
            else if (st.includes('Decay')) { cls = 'dec'; txt = c.side === 'LONG' ? '多⚠' : '空⚠'; }
            else if (st.includes('Stage2')) { cls = 's2'; txt = c.side === 'LONG' ? '多S2' : '空S2'; }
            else if (st.includes('Stage1')) { cls = 's1'; txt = c.side === 'LONG' ? '多S1' : '空S1'; }
            else if (st.includes('Orbit')) { cls = 'orb'; txt = c.side === 'LONG' ? '多轨' : '空轨'; }
            return `<td><button type="button" class="dyn-cell ${cls}" data-dyn-sym="${esc(sym)}" data-dyn-tf="${esc(tf)}" title="${esc(sym + ' ' + tf + ' · ' + st)}">${txt}</button></td>`;
          }).join('');
          return `<tr><th>${esc(shortSym)}</th>${cells}</tr>`;
        }).join('') + '</tbody></table></div>';
    } else {
      matrixHtml = '<div class="empty-copy">点击右上角 ↻ 加载全市场 15×9 矩阵。</div>';
    }

    el.innerHTML = `
      <div class="panel-head">
        <div><span class="eyebrow">DYNAMIC STATE MATRIX</span><h2>🌀 动态状态矩阵</h2></div>
        <div class="panel-head-actions">
          <button type="button" class="quiet-btn" id="dynBackToContractsBtn">📦 合约</button>
          <button type="button" class="quiet-btn" id="dynRefreshMatrixBtn">↻</button>
        </div>
      </div>
      <div class="dyn-filters">
        ${filterBtn('ALL', '全部')}
        ${filterBtn('STAGE3', '🚀 S3合流')}
        ${filterBtn('STATE_B', '🟠 慢缓快冲')}
        ${filterBtn('STATE_C', '🔴 三级减速')}
      </div>
      <div class="dyn-section-title">当前图拐点巡检（${curRows.length} 处 · 点击跳看）</div>
      <div class="dyn-inflection-list">${curListHtml}</div>
      <div class="dyn-section-title">全市场 15×9 矩阵（点击切换品种周期）</div>
      ${matrixHtml}
    `;
  }

  async function fetchMatrix(force = false) {
    if (state.matrixLoading) return;
    state.matrixLoading = true;
    state.matrixError = '';
    renderMatrixPanel();
    try {
      const r = await fetch('/api/dynamic-state/matrix' + (force ? '?refresh=1' : ''));
      if (!r.ok) throw new Error(r.status === 404 ? '后端尚未重启，暂只显示当前图巡检（重启研究台后可用 15×9 全局矩阵）' : `HTTP ${r.status}`);
      state.matrixData = await r.json();
    } catch (err) {
      state.matrixError = err.message;
    } finally {
      state.matrixLoading = false;
      renderMatrixPanel();
    }
  }

  function setPanelOpen(open) {
    state.panelOpen = Boolean(open);
    if (state.panelOpen && root.ModelReviewUI?.isActive?.()) {
      void root.ModelReviewUI.exit?.();
    }
    $('workspaceLayout')?.classList?.toggle('dynamic-matrix-mode', state.panelOpen);
    const panel = $('dynamicMatrixPanel');
    if (panel) panel.hidden = !state.panelOpen;
    if (state.panelOpen) {
      renderMatrixPanel();
      if (!state.matrixData && !state.matrixError) void fetchMatrix(false);
    }
  }

  function bindEvents() {
    $('switchToMatrixBtn')?.addEventListener('click', () => setPanelOpen(true));
    $('showDynamicStateOnChart')?.addEventListener('change', () => drawOverlay());

    $('dynamicStateLayer')?.addEventListener('click', e => {
      const pill = e.target?.closest?.('[data-dyn-pill-time]');
      if (!pill) return;
      e.preventDefault?.();
      e.stopPropagation?.();
      const t = pill.dataset.dynPillTime;
      state.lockedTime = (state.lockedTime != null && String(state.lockedTime) === String(t)) ? null : Number(t);
      drawOverlay();
    });

    $('dynamicStateBanner')?.addEventListener('click', e => {
      if (e.target?.id === 'dynLockToggleBtn') {
        if (state.lockedTime != null) state.lockedTime = null;
        else {
          const tl = ensureTimeline();
          const act = activeBarRow(tl);
          if (act) state.lockedTime = act.time;
        }
        drawOverlay();
        return;
      }
      const vb = e.target?.closest?.('[data-dyn-verdict]');
      if (vb) {
        const v = vb.dataset.dynVerdict;
        state.verdict = state.verdict === v ? '' : v;
        renderBanner();
        return;
      }
      if (e.target?.id === 'dynSaveSampleBtn') {
        void saveQuickSample();
      }
    });

    $('dynamicMatrixPanel')?.addEventListener('click', async e => {
      if (e.target?.id === 'dynBackToContractsBtn') { setPanelOpen(false); return; }
      if (e.target?.id === 'dynRefreshMatrixBtn') { void fetchMatrix(true); return; }
      const fb = e.target?.closest?.('[data-dyn-filter]');
      if (fb) { state.filter = fb.dataset.dynFilter; renderMatrixPanel(); return; }
      const jb = e.target?.closest?.('[data-dyn-jump]');
      if (jb) {
        const t = Number(jb.dataset.dynJump);
        state.lockedTime = t;
        root.ResearchUI?.jumpChartToTime?.(t);
        drawOverlay();
        return;
      }
      const cb = e.target?.closest?.('[data-dyn-sym]');
      if (cb) {
        const sym = cb.dataset.dynSym, tf = cb.dataset.dynTf;
        const ui = root.ResearchUI;
        if (ui?.selectContract && ui?.selectTimeframe) {
          await ui.selectContract(`tianqin:${sym}`);
          await ui.selectTimeframe(tf);
        }
      }
    });
  }

  function onCrosshair(time) {
    state.hoverTime = time != null ? time : null;
    if (state.lockedTime == null) drawOverlay();
  }

  function onBarsChanged() {
    state.cachedKey = '';
    state.cachedTimeline = null;
    state.lockedTime = null;
    state.hoverTime = null;
    if (state.panelOpen) renderMatrixPanel();
    drawOverlay();
  }

  if (typeof document !== 'undefined') {
    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', bindEvents);
    else bindEvents();
  }

  const apiObj = {
    analyzeSeriesTimeline,
    drawOverlay,
    onCrosshair,
    onBarsChanged,
    setPanelOpen,
    renderMatrixPanel,
    KIND_META,
  };

  root.DynamicMatrixUI = apiObj;
  if (typeof module !== 'undefined' && module.exports) module.exports = apiObj;
})(typeof window === 'undefined' ? globalThis : window);
