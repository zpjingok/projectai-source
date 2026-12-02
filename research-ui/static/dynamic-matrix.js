(function (root) {
  'use strict';

  const TRIADS = [[5, 10, 20], [10, 20, 35], [20, 35, 60], [35, 60, 120]];
  const STANDALONE_PAIRS = [[10, 20], [20, 35]];
  const ORBIT_PAIRS = [[20, 35], [35, 50], [50, 60]];
  const DIV_PAIRS = [[5, 10, 3], [10, 20, 5], [20, 35, 10]];
  const MA_PERIODS = [3, 5, 10, 20, 35, 50, 60, 120];
  const FULL_LADDER = [3, 5, 10, 20, 35, 60, 120];
  const CARRIER_LADDER = [10, 20, 35, 60, 120];
  const MACRO_ANCHOR_ORDER = [60, 35, 20];
  const MATRIX_TFS = ['2d', '1d', '240m', '120m', '60m', '30m', '15m', '10m', '5m'];
  const STAGE_PRIORITY = [
    'Stage3_Buy1_CorridorTurn',
    'Stage3_Buy2_ReCrossResume',
    'Stage2_CorridorPullback',
    'Stage1_ImpulseExpand',
    'Stage4_CruiseOrbit',
    'Stage4_SecondExpDecay',
    'Stage2_MidPause',
  ];
  const STAGE_PRIORITY_V4 = [
    'Stage3_Buy1_CorridorTurn',
    'Stage3_Buy2_ReCrossResume',
    'Stage2_CorridorPullback',
    'Stage1_ImpulseExpand',
    'Stage4_CruiseOrbit',
    'Stage4_SecondExpDecay',
    'Stage2_MidPause',
  ];

  const KIND_META = {
    STAGE3:        { label: '★S3合流',     pill: '🚀S3',          color: '#16a34a', bg: '#dcfce7', border: '#16a34a', text: '#14532d' },
    MACRO_DECAY:   { label: '🛑大级二段衰', pill: '🛑20×35衰',    color: '#b91c1c', bg: '#fee2e2', border: '#b91c1c', text: '#7f1d1d' },
    WAVE2_DECAY:   { label: '🟠二段背离',   pill: '🟠10×20背离',   color: '#ea580c', bg: '#ffedd5', border: '#ea580c', text: '#9a3412' },
    HANDOVER_5_10: { label: '🔄5×10移交',   pill: '🔄5×10移交',   color: '#0d9488', bg: '#ccfbf1', border: '#0d9488', text: '#115e59' },
    ARC_BUILD:     { label: '🟣成弧蓄势',   pill: '🟣成弧',        color: '#8b5cf6', bg: '#f3e8ff', border: '#8b5cf6', text: '#5b21b6' },
    ARC_FAILED:    { label: '⚠️成弧失败',  pill: '⚠️35缓·转35-60', color: '#f59e0b', bg: '#fef3c7', border: '#d97706', text: '#78350f' },
    STATE_C:       { label: '🔴空头风险态', pill: '🔴C',           color: '#dc2626', bg: '#fee2e2', border: '#dc2626', text: '#7f1d1d' },
    STATE_B:       { label: '🟠慢缓快冲',   pill: '🟠B',           color: '#d97706', bg: '#fef3c7', border: '#d97706', text: '#78350f' },
    STATE_A:       { label: '🟢快缓慢升',   pill: '',              color: '#059669', bg: '#d1fae5', border: '#059669', text: '#064e3b' },
    ORBIT:         { label: '🟦轨道巡航',   pill: '🟦轨道',        color: '#0284c7', bg: '#e0f2fe', border: '#0284c7', text: '#075985' },
    CRUISE:        { label: '🔹顺势过渡',   pill: '',              color: '#38bdf8', bg: '#f0f9ff', border: '#38bdf8', text: '#0369a1' },
    STAGE2:        { label: '🔵S2走廊',     pill: '',              color: '#3b82f6', bg: '#dbeafe', border: '#3b82f6', text: '#1e3a8a' },
    STAGE1:        { label: '🟢S1拉开',     pill: '',              color: '#10b981', bg: '#d1fae5', border: '#10b981', text: '#065f46' },
    NEUTRAL:       { label: '⚪震荡/纠缠',  pill: '',              color: '#cbd5e1', bg: '#f1f5f9', border: '#94a3b8', text: '#475569' },
  };

  const WAVE_DECAY_LABELS = {
    NONE: '无二段背离',
    WAVE2_HANDOVER_5_10: '🔄5×10衰竭移交(禁5-10S3·转看10-20)',
    WAVE2_DECAY_10_20: '🟠10×20二段背离(波段宜减仓/防反转)',
    WAVE2_DECAY_20_35: '🛑20×35二段背离(升维失败·大级终结)',
  };

  const CASCADE_LABELS = {
    STATE_C_MA10_REVERSED: '🔴MA10逆向(空仓等重启)',
    STATE_C_CASCADE_DECEL: '🔴三级减速(空仓/快退)',
    STATE_B_SLOW_THEN_FAST: '🟠慢缓快冲(慎追防尾涨)',
    STATE_ARC_BUILD: '🟣成弧蓄势(10拉20成弧)',
    STATE_ARC_FAILED_SHIFT: '⚠️35缓成弧失败(转35-60或等35复归)',
    STATE_A_FAST_SLOW_UP: '🟢快缓慢升(良性)',
    NEUTRAL: '常规',
  };

  const OBS_TAGS = [
    { id: 'continue',    text: '↗️ 趋势延续',     meta: '趋势延续' },
    { id: 'exhaust',     text: '⚠️ 动能衰竭/尾涨', meta: '动能衰竭-尾涨' },
    { id: 'flat_danger', text: '🛑 宜空仓/离场',   meta: '宜空仓-离场' },
    { id: 'unknown',     text: '❓ 暂不确定',     meta: '暂不确定' },
  ];

  const state = {
    panelOpen: false,
    matrixVersion: 'v4',
    filter: 'ALL',
    hoverTime: null,
    lockedTime: null,
    focusRange: null,
    blindHideFuture: false,
    activeBarKey: '',
    notesByBar: Object.create(null),
    matrixData: null,
    matrixLoading: false,
    matrixError: '',
    saveInFlight: false,
    cachedKey: '',
    cachedTimeline: null,
    lastUnderlaySig: '',
  };

  const $ = id => (typeof document !== 'undefined' ? document.getElementById(id) : null);
  const esc = v => String(v ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const finite = (...vals) => vals.every(v => typeof v === 'number' && Number.isFinite(v));
  const round4 = v => Math.round(v * 1e4) / 1e4;
  const round2 = v => Math.round(v * 1e2) / 1e2;

  function isGap(bar) {
    const v = bar?.gap_before;
    if (typeof v === 'boolean') return v;
    if (typeof v === 'string') return ['true', 'yes', '1'].includes(v.trim().toLowerCase());
    if (typeof v === 'number') return Number.isFinite(v) && v > 0;
    return false;
  }

  function segmentLengths(bars) {
    const lengths = new Array(bars.length);
    let cur = 0;
    for (let i = 0; i < bars.length; i++) {
      cur = (i === 0 || isGap(bars[i])) ? 1 : (cur + 1);
      lengths[i] = cur;
    }
    return lengths;
  }

  function computeSmaV3(closes, period, segLens) {
    const n = closes.length;
    const out = new Array(n).fill(NaN);
    if (n === 0 || period <= 0) return out;
    let rolling = 0.0;
    for (let i = 0; i < n; i++) {
      const c = closes[i];
      const sl = segLens[i];
      if (sl === 1) rolling = 0.0;
      if (!Number.isFinite(c)) { rolling = 0.0; continue; }
      rolling += c;
      if (sl > period) rolling -= closes[i - period];
      if (sl >= period) out[i] = rolling / period;
    }
    return out;
  }

  function computeEmaV3(closes, period, segLens) {
    const n = closes.length;
    const out = new Array(n).fill(NaN);
    if (n === 0 || period <= 0) return out;
    const alpha = 2.0 / (period + 1.0);
    let rolling = 0.0;
    let prev = NaN;
    for (let i = 0; i < n; i++) {
      const c = closes[i];
      const sl = segLens[i];
      if (sl === 1) { rolling = 0.0; prev = NaN; }
      if (!Number.isFinite(c)) { rolling = 0.0; prev = NaN; continue; }
      if (sl <= period) {
        rolling += c;
        if (sl === period) {
          prev = rolling / period;
          out[i] = prev;
        }
      } else {
        prev = alpha * c + (1.0 - alpha) * prev;
        out[i] = prev;
      }
    }
    return out;
  }

  function computeAtrV3(bars, segLens, period = 14) {
    const n = bars.length;
    const out = new Array(n).fill(NaN);
    if (n === 0 || period <= 0) return out;
    const trs = new Array(n);
    let rolling = 0.0;
    for (let i = 0; i < n; i++) {
      const h = Number(bars[i].high);
      const l = Number(bars[i].low);
      let tr;
      if (segLens[i] === 1) {
        tr = Math.max(h - l, 1e-9);
        rolling = 0.0;
      } else {
        const pc = Number(bars[i - 1].close);
        tr = Math.max(h - l, Math.abs(h - pc), Math.abs(l - pc), 1e-9);
      }
      trs[i] = tr;
      const sl = segLens[i];
      rolling += tr;
      if (sl > period) {
        rolling -= trs[i - period];
        out[i] = rolling / period;
      } else {
        out[i] = rolling / sl;
      }
    }
    return out;
  }

  function* segmentLengthsChunked(bars) {
    const lengths = new Array(bars.length);
    let cur = 0;
    for (let i = 0; i < bars.length; i++) {
      if (i && i % 512 === 0) yield;
      cur = (i === 0 || isGap(bars[i])) ? 1 : (cur + 1);
      lengths[i] = cur;
    }
    return lengths;
  }

  function* computeSmaV3Chunked(closes, period, segLens) {
    const n = closes.length;
    const out = new Array(n).fill(NaN);
    if (n === 0 || period <= 0) return out;
    let rolling = 0.0;
    for (let i = 0; i < n; i++) {
      if (i && i % 512 === 0) yield;
      const c = closes[i];
      const sl = segLens[i];
      if (sl === 1) rolling = 0.0;
      if (!Number.isFinite(c)) { rolling = 0.0; continue; }
      rolling += c;
      if (sl > period) rolling -= closes[i - period];
      if (sl >= period) out[i] = rolling / period;
    }
    return out;
  }

  function* computeEmaV3Chunked(closes, period, segLens) {
    const n = closes.length;
    const out = new Array(n).fill(NaN);
    if (n === 0 || period <= 0) return out;
    const alpha = 2.0 / (period + 1.0);
    let rolling = 0.0;
    let prev = NaN;
    for (let i = 0; i < n; i++) {
      if (i && i % 512 === 0) yield;
      const c = closes[i];
      const sl = segLens[i];
      if (sl === 1) { rolling = 0.0; prev = NaN; }
      if (!Number.isFinite(c)) { rolling = 0.0; prev = NaN; continue; }
      if (sl <= period) {
        rolling += c;
        if (sl === period) {
          prev = rolling / period;
          out[i] = prev;
        }
      } else {
        prev = alpha * c + (1.0 - alpha) * prev;
        out[i] = prev;
      }
    }
    return out;
  }

  function* computeAtrV3Chunked(bars, segLens, period = 14) {
    const n = bars.length;
    const out = new Array(n).fill(NaN);
    if (n === 0 || period <= 0) return out;
    const trs = new Array(n);
    let rolling = 0.0;
    for (let i = 0; i < n; i++) {
      if (i && i % 512 === 0) yield;
      const h = Number(bars[i].high);
      const l = Number(bars[i].low);
      let tr;
      if (segLens[i] === 1) {
        tr = Math.max(h - l, 1e-9);
        rolling = 0.0;
      } else {
        const pc = Number(bars[i - 1].close);
        tr = Math.max(h - l, Math.abs(h - pc), Math.abs(l - pc), 1e-9);
      }
      trs[i] = tr;
      const sl = segLens[i];
      rolling += tr;
      if (sl > period) {
        rolling -= trs[i - period];
        out[i] = rolling / period;
      } else {
        out[i] = rolling / sl;
      }
    }
    return out;
  }

  function evalTriadAtV3(closes, smas, emas, segLens, idx, triad) {
    const [f, m, s] = triad;
    const triadStr = `${f}-${m}-${s}`;
    if (idx < s + 15 || segLens[idx] < Math.max(12, s)) {
      return { triadStr, triad, f, m, s, side: 0, stage: 'INSUFFICIENT_DATA' };
    }
    const maF = smas[f], maM = smas[m], maS = smas[s], emaF = emas[f], emaM = emas[m], emaS = emas[s], ma3 = smas[3], ma5 = smas[5], ema3 = emas[3];
    if (!finite(
      maS[idx], maS[idx - 1], maS[idx - 15],
      emaS[idx], emaS[idx - 1], emaS[idx - 15],
      maF[idx], maF[idx - 1], maM[idx], maM[idx - 1],
      emaF[idx], emaF[idx - 1], emaM[idx], emaM[idx - 1],
      ma3[idx], ma3[idx - 1], ma5[idx], ma5[idx - 1],
      ema3[idx], ema3[idx - 1]
    )) {
      return { triadStr, triad, f, m, s, side: 0, stage: 'INSUFFICIENT_DATA' };
    }

    const dmaS = maS[idx] - maS[idx - 1];
    const demaS = emaS[idx] - emaS[idx - 1];
    const dmaF = maF[idx] - maF[idx - 1];
    const dmaM = maM[idx] - maM[idx - 1];
    const demaF = emaF[idx] - emaF[idx - 1];
    const demaM = emaM[idx] - emaM[idx - 1];
    const dma3 = ma3[idx] - ma3[idx - 1];
    const dema3 = ema3[idx] - ema3[idx - 1];
    const dma5 = ma5[idx] - ma5[idx - 1];

    function carrierOkAt(k, candSide) {
      if (k < 1 || !finite(maS[k], maS[k - 1], emaS[k], emaS[k - 1])) return false;
      const dsK = maS[k] - maS[k - 1];
      const desK = emaS[k] - emaS[k - 1];
      if (candSide * dsK > 0 && candSide * desK > 0) return true;
      if (candSide * desK > 0 && finite(maM[k], maM[k - 1], maM[idx], maS[idx])) {
        const gmsK = candSide * (maM[k] - maS[k]);
        const gmsPrev = candSide * (maM[k - 1] - maS[k - 1]);
        const gmsNow = candSide * (maM[idx] - maS[idx]);
        if ((gmsK > 0 || gmsNow > 0) && gmsK >= gmsPrev && candSide * dsK > -0.35 * Math.abs(desK)) {
          return true;
        }
      }
      return false;
    }

    let side = 0;
    if (
      carrierOkAt(idx, 1) && (
        maF[idx] > maS[idx] ||
        (emaF[idx] > emaS[idx] && ma3[idx] > maS[idx] && maF[idx] > maM[idx] && dma3 > dma5 && dma5 > 0 && dmaF > dmaM && dmaM > 0)
      )
    ) side = 1;
    else if (
      carrierOkAt(idx, -1) && (
        maF[idx] < maS[idx] ||
        (emaF[idx] < emaS[idx] && ma3[idx] < maS[idx] && maF[idx] < maM[idx] && dma3 < dma5 && dma5 < 0 && dmaF < dmaM && dmaM < 0)
      )
    ) side = -1;
    else return { triadStr, triad, f, m, s, side: 0, stage: 'NO_CARRIER' };

    const counterStackIntact = (
      s === 20 &&
      finite(smas[35][idx], smas[35][idx - 1], smas[60][idx]) &&
      side * (maS[idx] - smas[35][idx]) < 0 &&
      side * (smas[35][idx] - smas[60][idx]) < 0 &&
      side * (smas[35][idx] - smas[35][idx - 1]) < 0
    );
    if (counterStackIntact && idx >= 2 && finite(maS[idx - 2], emaS[idx - 2])) {
      const d2_s20 = (maS[idx] - maS[idx - 1]) - (maS[idx - 1] - maS[idx - 2]);
      const d2_es20 = (emaS[idx] - emaS[idx - 1]) - (emaS[idx - 1] - emaS[idx - 2]);
      const ma20DecelAgainst = (
        side * d2_es20 < -Math.abs(demaS) * 0.05 &&
        side * d2_s20 < -Math.abs(dmaS) * 0.05
      );
      if (ma20DecelAgainst) {
        return { triadStr, triad, f, m, s, side, stage: 'CARRIER_WAVERING' };
      }
    }

    let carrierUnbroken5 = true;
    for (let k = idx - 4; k <= idx; k++) {
      if (!finite(maS[k], maS[k - 1], emaS[k], emaS[k - 1], maF[k])) {
        carrierUnbroken5 = false;
        break;
      }
      if (
        !carrierOkAt(k, side) ||
        side * (maF[k] - maS[k]) <= 0
      ) {
        carrierUnbroken5 = false;
        break;
      }
    }

    const gapFmNow = side * (maF[idx] - maM[idx]);
    const gapFmPrev = side * (maF[idx - 1] - maM[idx - 1]);
    const gapMsNow = side * (maM[idx] - maS[idx]);
    const gapMsPrev = side * (maM[idx - 1] - maS[idx - 1]);
    const gapFsNow = side * (maF[idx] - maS[idx]);
    const gapFsPrev = side * (maF[idx - 1] - maS[idx - 1]);
    const sSlopeAligned = carrierOkAt(idx, side);
    const aligned5 = side * dma3 > 0 && side * dma5 > 0 && side * dmaF > 0 && side * dmaM > 0 && sSlopeAligned;

    if (!carrierUnbroken5) {
      const emaOrderOk = side * (emaF[idx] - emaM[idx]) > 0 && side * (emaF[idx] - emaS[idx]) > 0;
      if (
        !counterStackIntact &&
        aligned5 &&
        gapFmNow > 0 &&
        gapFmNow > gapFmPrev &&
        gapFsNow > gapFsPrev &&
        (gapMsNow > 0 || emaOrderOk)
      ) {
        return { triadStr, triad, f, m, s, side, stage: 'Stage1_ImpulseExpand' };
      }
      return { triadStr, triad, f, m, s, side, stage: 'CARRIER_WAVERING' };
    }

    let hadPb5 = false;
    for (let k = idx - 5; k < idx; k++) {
      if (finite(maF[k], maF[k - 1], maM[k]) && (side * (maF[k] - maF[k - 1]) <= 0 || side * (maF[k] - maM[k]) <= 0)) {
        hadPb5 = true;
        break;
      }
    }
    let hadFPb = false, had5Pb = false, had3Pb = false, had3Below5 = false;
    for (let k = idx - 3; k < idx; k++) {
      if (finite(maF[k], maF[k - 1]) && side * (maF[k] - maF[k - 1]) <= 0) hadFPb = true;
      if (finite(ma5[k], ma5[k - 1]) && side * (ma5[k] - ma5[k - 1]) <= 0) had5Pb = true;
      if (finite(ma3[k], ma3[k - 1]) && side * (ma3[k] - ma3[k - 1]) <= 0) had3Pb = true;
      if (finite(ma3[k], ma5[k]) && side * (ma3[k] - ma5[k]) < 0) had3Below5 = true;
    }
    const hadMa5Pb3 = hadFPb && had5Pb && (had3Pb || had3Below5);
    let hadCorr12 = false;
    for (let k = idx - 12; k < idx; k++) {
      if (finite(maF[k], maM[k], maS[k]) && side * (maF[k] - maM[k]) <= 0 && side * (maF[k] - maS[k]) > 0) {
        hadCorr12 = true;
        break;
      }
    }
    const inCorrNow = side * (maF[idx] - maM[idx]) <= 0 && side * (maF[idx] - maS[idx]) > 0;
    const fPulling = side * dmaF <= 0;

    const currExp3 = finite(maF[idx - 3]) ? side * (maF[idx] - maF[idx - 3]) : 0.0;
    let prevExpPeak = -Infinity;
    for (let k = idx - 18; k < idx - 3; k++) {
      if (k >= 3 && finite(maF[k], maF[k - 3])) {
        const val = side * (maF[k] - maF[k - 3]);
        if (val > prevExpPeak) prevExpPeak = val;
      }
    }
    if (!Number.isFinite(prevExpPeak)) prevExpPeak = currExp3;

    let stage;
    if (fPulling || inCorrNow) {
      if (
        inCorrNow &&
        side * dmaF > 0 &&
        side * dma3 > 0 &&
        side * dma5 > 0 &&
        side * (closes[idx] - maM[idx]) > 0 &&
        (gapFmNow > gapFmPrev || side * (demaF - demaM) > 0)
      ) {
        stage = 'Stage3_Buy1_CorridorTurn';
      } else {
        stage = 'Stage2_CorridorPullback';
      }
    } else {
      const dmaFPrev = (idx >= 2 && finite(maF[idx - 2])) ? (maF[idx - 1] - maF[idx - 2]) : dmaF;
      const msRelayExpanding = gapMsNow > 0 && gapMsNow > gapMsPrev;
      const fmReexpanding = (
        gapFmNow > gapFmPrev ||
        (
          hadMa5Pb3 &&
          ((gapFmNow > 0 && side * (demaF - demaM) > 0) || msRelayExpanding) &&
          side * (dma3 - dma5) > 0 &&
          side * (dmaF - dmaFPrev) > 0
        )
      );
      const s1SlopesOk = (
        aligned5 ||
        (side * dema3 > 0 && side * dma5 > 0 && side * dmaF > 0 && side * dmaM > 0 && sSlopeAligned && gapFmNow > gapFmPrev)
      );
      const fsExpanding = gapFsNow > gapFsPrev || (hadMa5Pb3 && msRelayExpanding);
      if (aligned5 && (hadPb5 || hadCorr12) && fmReexpanding) {
        stage = (currExp3 < prevExpPeak && !fsExpanding)
          ? 'Stage4_SecondExpDecay'
          : 'Stage3_Buy2_ReCrossResume';
      } else if (s1SlopesOk && gapFsNow > gapFsPrev && gapMsNow > 0) {
        stage = 'Stage1_ImpulseExpand';
      } else if (side * dmaF > 0 && side * dmaM > 0 && gapMsNow > 0) {
        stage = (currExp3 < prevExpPeak && gapFmNow < gapFmPrev)
          ? 'Stage4_SecondExpDecay'
          : 'Stage4_CruiseOrbit';
      } else {
        stage = 'Stage2_MidPause';
      }
    }

    return { triadStr, triad, f, m, s, side, stage };
  }

  function computeDepthsForSideV3(smas, emas, idx, side) {
    if (side === 0 || idx < 1) return { nStar: 0, maxBroken: 0 };
    let nStar = 0;
    let prevP = null;
    for (const p of FULL_LADDER) {
      const sNow = smas[p][idx], sPrev = smas[p][idx - 1];
      const eNow = emas[p][idx], ePrev = emas[p][idx - 1];
      if (!finite(sNow, sPrev, eNow, ePrev)) break;
      if (side * (sNow - sPrev) <= 0 || side * (eNow - ePrev) <= 0) break;
      if (prevP !== null && side * (smas[prevP][idx] - sNow) <= 0) break;
      nStar = p;
      prevP = p;
    }
    let maxBroken = 0;
    for (const p of CARRIER_LADDER) {
      const sNow = smas[p][idx], sPrev = smas[p][idx - 1];
      const eNow = emas[p][idx], ePrev = emas[p][idx - 1];
      if (!finite(sNow, sPrev, eNow, ePrev)) continue;
      if (side * (sNow - sPrev) <= 0 || side * (eNow - ePrev) <= 0) maxBroken = p;
    }
    return { nStar, maxBroken };
  }

  function computeMacroSideV3(smas, emas, idx) {
    if (idx < 1) return 0;
    let macroSide = 0;
    if (finite(smas[20][idx], smas[35][idx], smas[35][idx - 1], smas[60][idx], smas[60][idx - 1])) {
      const d35 = smas[35][idx] - smas[35][idx - 1];
      const d60 = smas[60][idx] - smas[60][idx - 1];
      const has120 = finite(smas[120][idx]);
      if (
        smas[20][idx] < smas[35][idx] &&
        smas[35][idx] < smas[60][idx] &&
        d35 < 0 &&
        (d60 <= 0 || (has120 && smas[60][idx] < smas[120][idx] && d35 < -Math.abs(d60)))
      ) {
        macroSide = -1;
      } else if (
        smas[20][idx] > smas[35][idx] &&
        smas[35][idx] > smas[60][idx] &&
        d35 > 0 &&
        (d60 >= 0 || (has120 && smas[60][idx] > smas[120][idx] && d35 > Math.abs(d60)))
      ) {
        macroSide = 1;
      }
    }
    if (macroSide !== 0) return macroSide;
    for (const p of MACRO_ANCHOR_ORDER) {
      const sNow = smas[p][idx], sPrev = smas[p][idx - 1];
      const eNow = emas[p][idx], ePrev = emas[p][idx - 1];
      if (!finite(sNow, sPrev, eNow, ePrev)) continue;
      const ds = sNow - sPrev, de = eNow - ePrev;
      if (ds > 0 && de > 0) return 1;
      if (ds < 0 && de < 0) return -1;
    }
    return 0;
  }

  function evalCascadeV3(closes, smas, emas, segLens, idx, side) {
    if (
      side === 0 ||
      idx < 25 ||
      segLens[idx] < 22 ||
      !finite(
        smas[20][idx], smas[20][idx - 1], smas[20][idx - 2],
        emas[20][idx], emas[20][idx - 1], emas[20][idx - 2],
        smas[10][idx], smas[10][idx - 1], smas[10][idx - 2],
        emas[10][idx], emas[10][idx - 1], emas[10][idx - 2],
        smas[5][idx], smas[5][idx - 1],
        smas[3][idx], smas[3][idx - 1]
      )
    ) {
      return {
        cascadeState: 'NEUTRAL',
        cascadeLabel: CASCADE_LABELS.NEUTRAL,
        decelOnsetIdx: null,
        slopes: null,
      };
    }

    const d3 = smas[3][idx] - smas[3][idx - 1];
    const d5 = smas[5][idx] - smas[5][idx - 1];
    const d10 = smas[10][idx] - smas[10][idx - 1];
    const d10Prev = smas[10][idx - 1] - smas[10][idx - 2];
    const d20 = smas[20][idx] - smas[20][idx - 1];
    const d20Prev = smas[20][idx - 1] - smas[20][idx - 2];
    const d2_10 = d10 - d10Prev;
    const d2_20 = d20 - d20Prev;

    const de10 = emas[10][idx] - emas[10][idx - 1];
    const d2e10 = de10 - (emas[10][idx - 1] - emas[10][idx - 2]);
    const de20 = emas[20][idx] - emas[20][idx - 1];
    const d2e20 = de20 - (emas[20][idx - 1] - emas[20][idx - 2]);

    const currPush = side * (closes[idx] - closes[idx - 1]);
    const tailDrop20 = segLens[idx] >= 22 ? -side * (closes[idx - 20] - closes[idx - 21]) : 0.0;
    const g10_20 = smas[10][idx] - smas[20][idx];
    const dGap10_20 = side * (d10 - d20);

    let slowCarrierOk = true;
    for (const p of [35, 60]) {
      const sNow = smas[p][idx], sPrev = smas[p][idx - 1];
      const eNow = emas[p][idx], ePrev = emas[p][idx - 1];
      if (finite(sNow, sPrev, eNow, ePrev)) {
        if (side * (sNow - sPrev) <= 0 || side * (eNow - ePrev) <= 0) slowCarrierOk = false;
      }
    }

    const epsE20 = 0.0;
    const epsS20 = 0.0;
    const hasMa35 = segLens[idx] >= 35 && finite(smas[35][idx], smas[35][idx - 1]);
    const hasMa35D2 = segLens[idx] >= 37 && finite(
      smas[35][idx], smas[35][idx - 1], smas[35][idx - 2],
      emas[35][idx], emas[35][idx - 1], emas[35][idx - 2]
    );
    const hasMa60 = segLens[idx] >= 60 && finite(smas[60][idx], smas[60][idx - 1]);
    const mature20_35 = !hasMa35 || side * (smas[20][idx] - smas[35][idx]) > 0;
    const ma20DecelNow = side * de20 > 0 && side * d2e20 < -epsE20 && side * d2_20 < -epsS20;

    const d35 = hasMa35 ? (smas[35][idx] - smas[35][idx - 1]) : 0.0;
    const d2_35 = hasMa35D2 ? (d35 - (smas[35][idx - 1] - smas[35][idx - 2])) : 0.0;
    const de35 = hasMa35D2 ? (emas[35][idx] - emas[35][idx - 1]) : 0.0;
    const d2e35 = hasMa35D2 ? (de35 - (emas[35][idx - 1] - emas[35][idx - 2])) : 0.0;

    let recentMa20DecelIdx = null;
    for (let j = Math.max(25, idx - 3); j < idx; j++) {
      if (segLens[j] < 22) continue;
      if (!finite(emas[20][j], emas[20][j - 1], emas[20][j - 2])) continue;
      const je20 = emas[20][j] - emas[20][j - 1];
      const j2e20 = je20 - (emas[20][j - 1] - emas[20][j - 2]);
      if (side * je20 > 0 && side * j2e20 < 0) recentMa20DecelIdx = j;
    }

    const counterSide = -side;
    const ma35DecelShift = (
      hasMa35D2 &&
      (
        side * de35 <= 0 ||
        side * d2_35 < -Math.abs(d35) * 0.02 ||
        side * d2e35 < -Math.abs(de35) * 0.02
      )
    );
    const arcFailedShift = (
      hasMa35D2 &&
      hasMa60 &&
      side * (smas[20][idx] - smas[35][idx]) > 0 &&
      side * (smas[35][idx] - smas[60][idx]) > 0 &&
      side * d35 > 0 &&
      side * g10_20 < 0 &&
      counterSide * d20 > 0 &&
      counterSide * de20 > 0 &&
      counterSide * d2_20 < -epsS20 &&
      counterSide * d2e20 < -epsE20 &&
      ma35DecelShift
    );
    const ma35SupportArc = (
      hasMa35D2 &&
      (
        (side * d35 >= 0 && side * de35 >= 0) ||
        (side * de35 > 0 && side * d2_35 > 0 && side * d2e35 > 0)
      )
    );

    let cascadeState = 'NEUTRAL';
    if (arcFailedShift) {
      cascadeState = 'STATE_ARC_FAILED_SHIFT';
    } else if (mature20_35 && side * d10 <= 0 && side * d5 <= 0 && (side * d2e20 < -epsE20 || side * d20 <= 0 || side * g10_20 <= 0)) {
      cascadeState = 'STATE_C_MA10_REVERSED';
    } else if (side * g10_20 > 0) {
      if (
        hasMa35 &&
        side * (smas[20][idx] - smas[35][idx]) <= 0 &&
        side * d20 > 0 &&
        side * de20 > 0 &&
        !ma20DecelNow &&
        side * d2e20 >= -epsE20 &&
        ma35SupportArc
      ) {
        cascadeState = 'STATE_ARC_BUILD';
      } else if (mature20_35 && (side * d5 <= 0 || side * d3 < side * d5) && side * d2_10 < 0 && (side * d2e20 < -epsE20 || side * d2_20 < -epsS20) && dGap10_20 < 0) {
        cascadeState = 'STATE_C_CASCADE_DECEL';
      } else if (mature20_35) {
        const b1 = ma20DecelNow && (
          (side * d5 > 0 && side * d10 > 0 && side * d2_10 > 0) ||
          (
            side * d10 > side * d20 &&
            side * d3 > 0 &&
            side * d5 > 0 &&
            (side * d3 > side * d5 || side * d5 > side * d10)
          )
        );
        const prevDe20 = emas[20][idx - 1] - emas[20][idx - 2];
        const prevD2e20 = (idx >= 26 && finite(emas[20][idx - 3]))
          ? (prevDe20 - (emas[20][idx - 2] - emas[20][idx - 3]))
          : 0.0;
        const justResumedAfterDecel = side * prevDe20 > 0 && side * prevD2e20 < 0 && side * d10Prev > 0;
        const b2 = (
          side * de20 > 0 && side * d2e20 > epsE20 && side * d5 > 0 && side * d2_10 > 0 && side * d3 > side * d5 &&
          (
            (recentMa20DecelIdx !== null && dGap10_20 < 0 && side * d2_10 > side * d2_20) ||
            (justResumedAfterDecel && side * d10 > side * d20)
          )
        );
        if (b1 || b2) {
          cascadeState = 'STATE_B_SLOW_THEN_FAST';
        } else if (
          (side * d10 <= 0 || side * d2_10 < 0 || (dGap10_20 < 0 && side * d10 < side * d20)) &&
          side * d20 > 0 && side * de20 > 0 && side * d2e20 >= -epsE20 && slowCarrierOk
        ) {
          cascadeState = 'STATE_A_FAST_SLOW_UP';
        }
      }
    }

    let decelOnsetIdx = null;
    if (cascadeState !== 'NEUTRAL') {
      let onset = idx;
      const lowerBound = Math.max(25, idx - 20);
      for (let j = idx; j >= lowerBound; j--) {
        if (segLens[j] < 22 || !finite(smas[10][j], smas[10][j - 2], emas[20][j], emas[20][j - 2])) break;
        const jD2_10 = (smas[10][j] - smas[10][j - 1]) - (smas[10][j - 1] - smas[10][j - 2]);
        const jD2e20 = (emas[20][j] - emas[20][j - 1]) - (emas[20][j - 1] - emas[20][j - 2]);
        const jD10 = smas[10][j] - smas[10][j - 1];
        if (side * jD2e20 < 0 || side * jD2_10 < 0 || side * jD10 <= 0) onset = j;
        else break;
      }
      if (cascadeState === 'STATE_B_SLOW_THEN_FAST' && recentMa20DecelIdx !== null) {
        onset = Math.min(onset, recentMa20DecelIdx);
      }
      decelOnsetIdx = onset;
    }

    return {
      cascadeState,
      cascadeLabel: CASCADE_LABELS[cascadeState],
      decelOnsetIdx,
      slopes: {
        d3: round4(d3),
        d5: round4(d5),
        d10: round4(d10),
        d20: round4(d20),
        d2_10: round4(d2_10),
        d2_20: round4(d2_20),
        d_ema10: round4(de10),
        d2_ema10: round4(d2e10),
        d_ema20: round4(de20),
        d2_ema20: round4(d2e20),
        d_gap10_20: round4(dGap10_20),
        curr_push: round4(currPush),
        tail_drop_20: round4(tailDrop20),
      },
    };
  }

  function projectNextBarV3(closes, smas, emas, atrs, segLens, idx, side, triad) {
    const [f, m, s] = triad;
    if (side === 0 || idx < s || segLens[idx] < s + 1) return null;
    const smaF = smas[f][idx];
    const emaF = emas[f][idx];
    const cNow = closes[idx];
    const atrRaw = atrs[idx];
    const cDropF = closes[idx + 1 - f];
    const cPrevDropF = closes[idx - f];
    const cDropM = closes[idx + 1 - m];
    const cDropS = closes[idx + 1 - s];
    if (!finite(smaF, emaF, cNow, atrRaw, cDropF, cPrevDropF, cDropM, cDropS)) return null;

    const atrNow = Math.max(atrRaw, 1e-9);
    const pKeepSmaF = cDropF;
    const pKeepEmaF = emaF;
    const pAboveSmaF = smaF;
    const pKeepFStrict = side > 0 ? Math.max(pKeepSmaF, pKeepEmaF) : Math.min(pKeepSmaF, pKeepEmaF);
    const pAccelF = cNow + (cDropF - cPrevDropF);
    const pExpandFm = (m * cDropF - f * cDropM) / (m - f);
    const pExpandFs = (s * cDropF - f * cDropS) / (s - f);
    const pKeepSmaS = cDropS;
    const op = side > 0 ? '>' : '<';

    return {
      triadLabel: `${f}-${m}-${s}`,
      op,
      pKeepSma: round4(pKeepSmaF),
      pKeepEma: round4(pKeepEmaF),
      pAboveSma: round4(pAboveSmaF),
      pKeep: round4(pKeepFStrict),
      pAccel: round4(pAccelF),
      pExpandFm: round4(pExpandFm),
      pExpand: round4(pExpandFs),
      pKeepS: round4(pKeepSmaS),
      cushKeep: round2(side * (cNow - pKeepFStrict) / atrNow),
      cushKeepSma: round2(side * (cNow - pKeepSmaF) / atrNow),
      cushKeepEma: round2(side * (cNow - pKeepEmaF) / atrNow),
      cushAccel: round2(side * (cNow - pAccelF) / atrNow),
      cushExpFm: round2(side * (cNow - pExpandFm) / atrNow),
      cushExp: round2(side * (cNow - pExpandFs) / atrNow),
      cushKeepS: round2(side * (cNow - pKeepSmaS) / atrNow),
      atr: round4(atrNow),
    };
  }

  function composeRowDisplay(hasStage3, prevHasStage3, stage3Stage, stage, cascadeState, overlapCount = 0, highlightTriad = 'NONE') {
    const s3Num = stage3Stage === 'Stage3_Buy1_CorridorTurn' ? '①' : (stage3Stage === 'Stage3_Buy2_ReCrossResume' ? '②' : '');
    let kind = 'NEUTRAL';
    if (hasStage3) kind = 'STAGE3';
    else if (cascadeState === 'STATE_ARC_FAILED_SHIFT') kind = 'ARC_FAILED';
    else if (cascadeState === 'STATE_ARC_BUILD') kind = 'ARC_BUILD';
    else if (cascadeState === 'STATE_C_MA10_REVERSED' || cascadeState === 'STATE_C_CASCADE_DECEL') kind = 'STATE_C';
    else if (cascadeState === 'STATE_B_SLOW_THEN_FAST') kind = 'STATE_B';
    else if (cascadeState === 'STATE_A_FAST_SLOW_UP') kind = 'STATE_A';
    else if (stage === 'Stage2_CorridorPullback') kind = 'STAGE2';
    else if (stage === 'Stage1_ImpulseExpand') kind = 'STAGE1';

    let badge = '';
    if (hasStage3 && cascadeState === 'STATE_B_SLOW_THEN_FAST') badge = `🚀S3${s3Num}+🟠B`;
    else if (hasStage3 && cascadeState === 'STATE_C_MA10_REVERSED') badge = `🚀S3${s3Num}+🔴10逆`;
    else if (hasStage3 && cascadeState === 'STATE_C_CASCADE_DECEL') badge = `🚀S3${s3Num}+🔴C`;
    else if (hasStage3) badge = `🚀S3${s3Num}`;
    else if (cascadeState === 'STATE_ARC_FAILED_SHIFT') badge = '⚠️35缓·转35-60';
    else if (cascadeState === 'STATE_ARC_BUILD') badge = '🟣成弧';
    else if (cascadeState === 'STATE_C_MA10_REVERSED') badge = '🔴10逆';
    else if (cascadeState === 'STATE_C_CASCADE_DECEL') badge = '🔴C';
    else if (cascadeState === 'STATE_B_SLOW_THEN_FAST') badge = '🟠B';
    else if (stage === 'Stage1_ImpulseExpand' && overlapCount >= 2) badge = `🟢S1·${overlapCount}重`;

    let fullBadge = badge || (KIND_META[kind] ? KIND_META[kind].label : '');
    if (overlapCount >= 2 && highlightTriad && highlightTriad !== 'NONE') {
      if (hasStage3) fullBadge = `${badge}·${highlightTriad}重叠`;
      else if (cascadeState === 'NEUTRAL' && stage === 'Stage1_ImpulseExpand') fullBadge = `🟢S1·${highlightTriad}重叠`;
      else if (cascadeState === 'NEUTRAL' && stage === 'Stage2_CorridorPullback') fullBadge = `🔵S2·${highlightTriad}重叠`;
    }

    const freshS3 = hasStage3 && !prevHasStage3;
    const dangerS3 = hasStage3 && (cascadeState === 'STATE_B_SLOW_THEN_FAST' || cascadeState.startsWith('STATE_C'));
    const pillPriority = (freshS3 || dangerS3)
      ? 0
      : (cascadeState.startsWith('STATE_C')
        ? 1
        : ((cascadeState === 'STATE_B_SLOW_THEN_FAST' || cascadeState === 'STATE_ARC_FAILED_SHIFT' || (kind === 'STAGE1' && overlapCount >= 2)) ? 2 : 3));
    return { kind, badge, fullBadge, overlapCount, pillPriority };
  }

  function analyzeSeriesTimelineV3(bars) {
    const n = Array.isArray(bars) ? bars.length : 0;
    if (n === 0) return { bars: [], smas: {}, emas: {}, rows: [], byTime: new Map(), inflections: [] };

    const closes = bars.map(b => Number(b.close));
    const segLens = segmentLengths(bars);
    const smas = {};
    const emas = {};
    for (const p of MA_PERIODS) {
      smas[p] = computeSmaV3(closes, p, segLens);
      emas[p] = computeEmaV3(closes, p, segLens);
    }
    const atrs = computeAtrV3(bars, segLens, 14);
    const rows = new Array(n);
    const byTime = new Map();
    const inflections = [];
    let prevPillSig = '';

    for (let i = 0; i < n; i++) {
      const bar = bars[i];
      if (i < 35 || segLens[i] < 20 || !finite(smas[20][i], smas[20][i - 1], emas[20][i], emas[20][i - 1])) {
        const emptyRow = {
          index: i,
          time: bar.time,
          close: round4(closes[i]),
          atr: Number.isFinite(atrs[i]) ? round4(atrs[i]) : 0.0,
          kind: 'NEUTRAL',
          badge: '',
          fullBadge: '',
          pillPriority: 9,
          side: 0,
          triad: [10, 20, 35],
          active_triad: '10-20-35',
          overlapTriads: [],
          overlapCount: 0,
          highlightPeriods: [],
          highlightTriad: 'NONE',
          wideCorridor: { pair: 'NONE', widthAtr: 0.0, dGapAtr: 0.0, expanding: false, isWide: false },
          stage: 'INSUFFICIENT',
          hasStage3: false,
          stage3Triad: null,
          stage3Stage: null,
          stage3Triads: [],
          cascadeState: 'NEUTRAL',
          cascadeLabel: CASCADE_LABELS.NEUTRAL,
          decelOnsetIdx: null,
          maRelation: 'NEUTRAL',
          nStar: 0,
          maxBrokenCarrierDepth: 0,
          slopes: null,
          proj: null,
        };
        rows[i] = emptyRow;
        byTime.set(String(bar.time), emptyRow);
        prevPillSig = '';
        continue;
      }

      const tRes = TRIADS.map(t => evalTriadAtV3(closes, smas, emas, segLens, i, t));
      const macroSide = computeMacroSideV3(smas, emas, i);

      let active = null;
      for (const stName of STAGE_PRIORITY) {
        const hit = tRes.find(x => x.stage === stName);
        if (hit) { active = hit; break; }
      }
      if (!active) active = { triadStr: '10-20-35', triad: [10, 20, 35], f: 10, m: 20, s: 35, side: macroSide, stage: 'Chop_NoCarrier' };

      const side = Number(active.side || macroSide);
      const { nStar, maxBroken } = computeDepthsForSideV3(smas, emas, i, side);

      const s3Hits = tRes.filter(x => x.stage === 'Stage3_Buy1_CorridorTurn' || x.stage === 'Stage3_Buy2_ReCrossResume');
      const hasStage3 = s3Hits.length > 0;
      const primaryS3 = s3Hits[0] || null;

      const casInfo = evalCascadeV3(closes, smas, emas, segLens, i, side);
      const prevHasStage3 = i > 0 ? Boolean(rows[i - 1]?.hasStage3) : false;
      const displayTriad = (
        casInfo.cascadeState === 'STATE_ARC_FAILED_SHIFT' &&
        (active.triadStr === '5-10-20' || active.triadStr === '10-20-35' || active.stage === 'Chop_NoCarrier')
      )
        ? [20, 35, 60]
        : ((!hasStage3 && casInfo.cascadeState === 'STATE_ARC_BUILD') ? [10, 20, 35] : active.triad.slice());
      const displayTriadStr = `${displayTriad[0]}-${displayTriad[1]}-${displayTriad[2]}`;

      let overlapTriads = [];
      let highlightPeriods = [];
      let highlightTriad = 'NONE';
      let overlapCount = 0;
      if (side !== 0) {
        if (
          casInfo.cascadeState === 'STATE_ARC_FAILED_SHIFT' ||
          (!hasStage3 && casInfo.cascadeState === 'STATE_ARC_BUILD')
        ) {
          overlapTriads = displayTriadStr !== 'NONE' ? [displayTriadStr] : [];
        } else {
          let targetStages;
          if (hasStage3) {
            targetStages = ['Stage3_Buy1_CorridorTurn', 'Stage3_Buy2_ReCrossResume', 'Stage1_ImpulseExpand'];
          } else if (active.stage === 'Stage1_ImpulseExpand' || active.stage === 'Stage2_CorridorPullback') {
            targetStages = ['Stage1_ImpulseExpand', 'Stage2_CorridorPullback'];
          } else {
            targetStages = [active.stage];
          }
          overlapTriads = tRes
            .filter(st => Number(st.side || 0) === side && targetStages.includes(st.stage))
            .map(st => st.triadStr);
          if (displayTriadStr !== 'NONE' && !overlapTriads.includes(displayTriadStr)) {
            overlapTriads.push(displayTriadStr);
          }
        }
        const periodSet = new Set();
        for (const ts of overlapTriads) {
          for (const pStr of ts.split('-')) periodSet.add(Number(pStr));
        }
        highlightPeriods = periodSet.size ? Array.from(periodSet).sort((a, b) => a - b) : displayTriad.slice();
        highlightTriad = highlightPeriods.join('-');
        overlapCount = overlapTriads.length;
      }

      let wideCorridor = { pair: 'NONE', widthAtr: 0.0, dGapAtr: 0.0, expanding: false, isWide: false };
      if (side !== 0 && Number.isFinite(atrs[i]) && atrs[i] > 0) {
        let bestW = -1.0;
        for (const [p1, p2] of [[10, 20], [20, 35], [35, 60]]) {
          if (!finite(smas[p1][i], smas[p2][i], smas[p1][i - 1], smas[p2][i - 1], emas[p2][i], emas[p2][i - 1])) continue;
          const gapPairNow = side * (smas[p1][i] - smas[p2][i]);
          const demaSlow = emas[p2][i] - emas[p2][i - 1];
          if (gapPairNow > 0 && side * demaSlow > 0) {
            const gapPairPrev = side * (smas[p1][i - 1] - smas[p2][i - 1]);
            const wAtr = gapPairNow / atrs[i];
            const dgAtr = (gapPairNow - gapPairPrev) / atrs[i];
            const expPair = dgAtr > 0;
            const isW = Boolean(wAtr >= 0.5 || (wAtr >= 0.25 && expPair && dgAtr >= 0.04));
            if (wAtr > bestW) {
              bestW = wAtr;
              wideCorridor = {
                pair: `${p1}-${p2}`,
                widthAtr: round4(wAtr),
                dGapAtr: round4(dgAtr),
                expanding: Boolean(expPair),
                isWide: isW,
              };
            }
          }
        }
      }

      const disp = composeRowDisplay(
        hasStage3,
        prevHasStage3,
        primaryS3 ? primaryS3.stage : null,
        active.stage,
        casInfo.cascadeState,
        overlapCount,
        highlightTriad
      );
      const proj = side !== 0 ? projectNextBarV3(closes, smas, emas, atrs, segLens, i, side, displayTriad) : null;

      const row = {
        index: i,
        time: bar.time,
        close: round4(closes[i]),
        atr: round4(atrs[i]),
        kind: disp.kind,
        badge: disp.badge,
        fullBadge: disp.fullBadge,
        pillPriority: disp.pillPriority,
        cascadeState: casInfo.cascadeState,
        cascadeLabel: casInfo.cascadeLabel,
        decelOnsetIdx: casInfo.decelOnsetIdx,
        maRelation: casInfo.cascadeState,
        side,
        triad: displayTriad,
        active_triad: displayTriadStr,
        overlapTriads,
        overlapCount,
        highlightPeriods,
        highlightTriad,
        wideCorridor,
        stage: active.stage,
        hasStage3,
        stage3Triad: primaryS3 ? primaryS3.triadStr : null,
        stage3Stage: primaryS3 ? primaryS3.stage : null,
        stage3Triads: s3Hits.map(x => x.triadStr),
        nStar,
        maxBrokenCarrierDepth: maxBroken,
        slopes: casInfo.slopes,
        proj,
      };
      rows[i] = row;
      byTime.set(String(bar.time), row);

      const pillSig = disp.badge
        ? `${row.hasStage3 ? row.stage3Stage : (disp.kind === 'STAGE1' ? `S1_${overlapCount}` : '')}|${row.cascadeState}`
        : '';
      if (pillSig && pillSig !== prevPillSig) inflections.push(row);
      prevPillSig = pillSig;
    }

    return { bars, smas, emas, rows, byTime, inflections };
  }

  // ==================== v4 Engine (Zero-Magic Triad + Parallel Orbit + Standalone 10-20/20-35 + D(f,m) Divergence) ====================

  function updateOrbitTrackersV4(orbitTrackers, closes, smas, emas, atr, sl, idx) {
    if (sl === 1) {
      for (const k of Object.keys(orbitTrackers)) {
        orbitTrackers[k].side = 0;
        orbitTrackers[k].run = 0;
      }
    }
    const activePairs = [];
    let orbitSide = 0;
    for (const [p1, p2] of ORBIT_PAIRS) {
      const key = `${p1}-${p2}`;
      const st = orbitTrackers[key];
      if (
        idx < p2 + 2 ||
        sl < p2 ||
        !finite(
          smas[10][idx], smas[20][idx], smas[35][idx], smas[p1][idx], smas[p2][idx],
          smas[20][idx - 1], smas[35][idx - 1], smas[p1][idx - 1], smas[p2][idx - 1],
          emas[p1][idx], emas[p1][idx - 1], emas[p2][idx], emas[p2][idx - 1], atr
        ) ||
        atr <= 0
      ) {
        st.side = 0;
        st.run = 0;
        continue;
      }
      const rawG = smas[p1][idx] - smas[p2][idx];
      const s = rawG > 0 ? 1 : (rawG < 0 ? -1 : 0);
      if (s === 0) {
        st.side = 0;
        st.run = 0;
        continue;
      }
      const chain = [10, 20, 35];
      if (p2 >= 50) chain.push(50);
      if (p2 >= 60) chain.push(60);
      let stackOk = true;
      for (let k = 0; k < chain.length - 1; k++) {
        if (s * (smas[chain[k]][idx] - smas[chain[k + 1]][idx]) <= 0) {
          stackOk = false;
          break;
        }
      }
      let slopesOk = s * (emas[p2][idx] - emas[p2][idx - 1]) > 0;
      if (slopesOk) {
        for (let k = 1; k < chain.length; k++) {
          const p = chain[k];
          if (s * (smas[p][idx] - smas[p][idx - 1]) <= 0) {
            slopesOk = false;
            break;
          }
        }
      }
      const minGapAtr = Math.max(0.22, 1.0 * (p2 - p1) / p2);
      const gAtr = Math.abs(rawG) / atr;
      const cOk = (s * (closes[idx] - smas[35][idx]) > 0) && (s * (closes[idx] - smas[20][idx]) >= -0.35 * atr);
      const stepOk = stackOk && slopesOk && cOk && (gAtr >= minGapAtr);
      if (stepOk && s === st.side) {
        st.run += 1;
      } else if (stepOk) {
        st.side = s;
        st.run = 1;
      } else {
        st.side = 0;
        st.run = 0;
      }
      if (st.run >= 5) {
        const d1 = s * (smas[p1][idx] - smas[p1][idx - 1]);
        const d2 = s * (smas[p2][idx] - smas[p2][idx - 1]);
        const de1 = s * (emas[p1][idx] - emas[p1][idx - 1]);
        const ratio = Math.min(d1, d2) / Math.max(d1, d2);
        const dgAtr = Math.abs((smas[p1][idx] - smas[p2][idx]) - (smas[p1][idx - 1] - smas[p2][idx - 1])) / atr;
        const maxDg = 0.25 * ((p2 - p1) / 15.0) + 0.05;
        if (ratio >= 0.25 && dgAtr <= maxDg && (de1 > 0 || gAtr >= 1.6 * minGapAtr)) {
          if (orbitSide === 0 || orbitSide === s) {
            orbitSide = s;
            activePairs.push(key);
          }
        }
      }
    }
    const pSet = new Set();
    for (const ps of activePairs) for (const part of ps.split('-')) pSet.add(Number(part));
    const periods = Array.from(pSet).sort((a, b) => a - b);
    return { side: orbitSide, pairs: activePairs, periods, count: activePairs.length };
  }

  function evalTriadAtV4(closes, smas, emas, atrs, segLens, idx, triad) {
    const [f, m, s] = triad;
    const triadStr = `${f}-${m}-${s}`;
    // 尺度对齐预热（替代固定 s+15 / max(12, s)）：保证 idx >= s+f 且连续无 gap 段至少 s 根
    if (idx < s + f || segLens[idx] < s) {
      return { triadStr, triad: [f, m, s], f, m, s, side: 0, stage: 'INSUFFICIENT_DATA' };
    }
    const maF = smas[f], maM = smas[m], maS = smas[s], emaF = emas[f], emaM = emas[m], emaS = emas[s], ma3 = smas[3], ma5 = smas[5], ema3 = emas[3];
    if (!finite(
      maS[idx], maS[idx - 1], maS[idx - f],
      emaS[idx], emaS[idx - 1],
      maF[idx], maF[idx - 1], maM[idx], maM[idx - 1],
      emaF[idx], emaF[idx - 1], emaM[idx], emaM[idx - 1],
      ma3[idx], ma3[idx - 1], ma5[idx], ma5[idx - 1], ema3[idx], ema3[idx - 1]
    )) {
      return { triadStr, triad: [f, m, s], f, m, s, side: 0, stage: 'INSUFFICIENT_DATA' };
    }

    const dmaS = maS[idx] - maS[idx - 1];
    const demaS = emaS[idx] - emaS[idx - 1];
    const dmaF = maF[idx] - maF[idx - 1];
    const dmaM = maM[idx] - maM[idx - 1];
    const demaF = emaF[idx] - emaF[idx - 1];
    const demaM = emaM[idx] - emaM[idx - 1];
    const dma3 = ma3[idx] - ma3[idx - 1];
    const dema3 = ema3[idx] - ema3[idx - 1];
    const dma5 = ma5[idx] - ma5[idx - 1];

    function carrierOkAt(k, candSide) {
      if (k < 1 || segLens[k] < 2 || !finite(maS[k], maS[k - 1], emaS[k], emaS[k - 1])) return false;
      const dsK = maS[k] - maS[k - 1];
      const desK = emaS[k] - emaS[k - 1];
      if (candSide * dsK > 0 && candSide * desK > 0) return true;
      if (candSide * desK > 0 && finite(maM[k], maM[k - 1], maM[idx], maS[idx])) {
        const gmsK = candSide * (maM[k] - maS[k]);
        const gmsPrev = candSide * (maM[k - 1] - maS[k - 1]);
        const gmsNow = candSide * (maM[idx] - maS[idx]);
        if ((gmsK > 0 || gmsNow > 0) && gmsK >= gmsPrev && candSide * dsK > -0.35 * Math.abs(desK)) {
          return true;
        }
      }
      return false;
    }

    let side = 0;
    if (
      carrierOkAt(idx, 1) && (
        maF[idx] > maS[idx] ||
        (emaF[idx] > emaS[idx] && ma3[idx] > maS[idx] && maF[idx] > maM[idx] && dma3 > dma5 && dma5 > 0 && dmaF > dmaM && dmaM > 0)
      )
    ) side = 1;
    else if (
      carrierOkAt(idx, -1) && (
        maF[idx] < maS[idx] ||
        (emaF[idx] < emaS[idx] && ma3[idx] < maS[idx] && maF[idx] < maM[idx] && dma3 < dma5 && dma5 < 0 && dmaF < dmaM && dmaM < 0)
      )
    ) side = -1;
    else return { triadStr, triad: [f, m, s], f, m, s, side: 0, stage: 'NO_CARRIER' };

    if (s === 120 && finite(smas[10][idx], smas[20][idx], smas[35][idx], smas[60][idx], smas[35][idx - 1], smas[60][idx - 1])) {
      if (
        side * (smas[10][idx] - smas[20][idx]) < 0 &&
        side * (smas[20][idx] - smas[35][idx]) < 0 &&
        side * (smas[35][idx] - smas[60][idx]) < 0 &&
        side * (smas[35][idx] - smas[35][idx - 1]) < 0 &&
        side * (smas[60][idx] - smas[60][idx - 1]) < 0
      ) {
        return { triadStr, triad: [f, m, s], f, m, s, side, stage: 'CARRIER_WAVERING' };
      }
    }

    const counterStackIntact = (
      s === 20 &&
      idx >= 2 &&
      segLens[idx] >= 3 &&
      finite(smas[35][idx], smas[35][idx - 1], smas[35][idx - 2], smas[60][idx]) &&
      side * (maS[idx] - smas[35][idx]) < 0 &&
      side * (smas[35][idx] - smas[60][idx]) < 0 &&
      side * (smas[35][idx] - smas[35][idx - 1]) < 0 &&
      side * (smas[35][idx - 1] - smas[35][idx - 2]) < 0 &&
      side * (closes[idx] - smas[60][idx]) < 0
    );
    if (counterStackIntact && idx >= 2 && finite(maS[idx - 2], emaS[idx - 2])) {
      const d2_s20 = (maS[idx] - maS[idx - 1]) - (maS[idx - 1] - maS[idx - 2]);
      const d2_es20 = (emaS[idx] - emaS[idx - 1]) - (emaS[idx - 1] - emaS[idx - 2]);
      if (side * d2_es20 < -Math.abs(demaS) * 0.05 && side * d2_s20 < -Math.abs(dmaS) * 0.05) {
        return { triadStr, triad: [f, m, s], f, m, s, side, stage: 'CARRIER_WAVERING' };
      }
    }

    // 连续同向载体长度（因果向上游扫描至多 m 根）：替代旧版硬编码 idx-4..idx 5根一刀切
    let carrierRun = 0;
    const maxScan = Math.min(m, segLens[idx] - 1);
    for (let step = 0; step < maxScan; step++) {
      const k = idx - step;
      if (k < 1 || !finite(maF[k], maS[k])) break;
      if (!carrierOkAt(k, side) || side * (maF[k] - maS[k]) <= 0) break;
      carrierRun += 1;
    }

    const gapFmNow = side * (maF[idx] - maM[idx]);
    const gapFmPrev = side * (maF[idx - 1] - maM[idx - 1]);
    const gapMsNow = side * (maM[idx] - maS[idx]);
    const gapMsPrev = side * (maM[idx - 1] - maS[idx - 1]);
    const gapFsNow = side * (maF[idx] - maS[idx]);
    const gapFsPrev = side * (maF[idx - 1] - maS[idx - 1]);
    const sSlopeAligned = carrierOkAt(idx, side);
    const aligned5 = side * dma3 > 0 && side * dma5 > 0 && side * dmaF > 0 && side * dmaM > 0 && sSlopeAligned;

    const tauF = Math.max(2, Math.floor((f + 1) / 2));
    const tauM = Math.max(3, Math.floor((m + 1) / 2));
    const fanEstablished = (
      !counterStackIntact &&
      carrierRun >= 2 &&
      gapFmNow > 0 &&
      gapMsNow > 0 &&
      idx - carrierRun >= 0 &&
      finite(emaS[idx - carrierRun]) &&
      side * (emaS[idx] - emaS[idx - carrierRun]) > 0
    );
    const carrierSteady = (carrierRun >= (counterStackIntact ? tauM : tauF)) || fanEstablished;

    if (!carrierSteady) {
      const emaOrderOk = side * (emaF[idx] - emaM[idx]) > 0 && side * (emaF[idx] - emaS[idx]) > 0;
      if (!counterStackIntact && aligned5 && gapFmNow > 0 && gapFmNow > gapFmPrev && gapFsNow > gapFsPrev && (gapMsNow > 0 || emaOrderOk)) {
        return { triadStr, triad: [f, m, s], f, m, s, side, stage: 'Stage1_ImpulseExpand', isStandalonePair: false, isParallelOrbit: false };
      }
      return { triadStr, triad: [f, m, s], f, m, s, side, stage: 'CARRIER_WAVERING' };
    }

    // 与三线尺度 f / m 对齐的因果记忆窗（受 segLens 截断），替代旧版硬编码 5 / 12 / 18
    const pbSpan = Math.min(f, segLens[idx] - 1);
    const corrSpan = Math.min(m, segLens[idx] - 1);
    let hadPbF = false;
    for (let k = idx - pbSpan; k < idx; k++) {
      if (finite(maF[k], maF[k - 1], maM[k]) && (side * (maF[k] - maF[k - 1]) <= 0 || side * (maF[k] - maM[k]) <= 0)) {
        hadPbF = true;
        break;
      }
    }
    let hadTightFlag = pbSpan >= tauF && gapMsNow > 0;
    if (hadTightFlag) {
      for (let k = idx - tauF; k < idx; k++) {
        if (
          !finite(maF[k], maM[k], maF[k - 1], maM[k - 1]) ||
          side * (maF[k] - maM[k]) <= 0 ||
          side * (maF[k] - maM[k]) >= side * (maF[k - 1] - maM[k - 1])
        ) {
          hadTightFlag = false;
          break;
        }
      }
    }
    const tauTrig = Math.floor((5 + 1) / 2);
    const trigSpan = Math.min(tauTrig, segLens[idx] - 1);
    let hadFPb = false, had5Pb = false, had3Pb = false, had3Below5 = false;
    for (let k = idx - trigSpan; k < idx; k++) {
      if (finite(maF[k], maF[k - 1]) && side * (maF[k] - maF[k - 1]) <= 0) hadFPb = true;
      if (finite(ma5[k], ma5[k - 1]) && side * (ma5[k] - ma5[k - 1]) <= 0) had5Pb = true;
      if (finite(ma3[k], ma3[k - 1]) && side * (ma3[k] - ma3[k - 1]) <= 0) had3Pb = true;
      if (finite(ma3[k], ma5[k]) && side * (ma3[k] - ma5[k]) < 0) had3Below5 = true;
    }
    const hadMa5Pb = trigSpan >= 1 && hadFPb && had5Pb && (had3Pb || had3Below5);

    let hadCorrM = false;
    for (let k = idx - corrSpan; k < idx; k++) {
      if (carrierOkAt(k, side) && finite(maF[k], maM[k], maS[k]) && side * (maF[k] - maM[k]) <= 0 && side * (maF[k] - maS[k]) > 0) {
        hadCorrM = true;
        break;
      }
    }
    const inCorrNow = side * (maF[idx] - maM[idx]) <= 0 && side * (maF[idx] - maS[idx]) > 0;
    const fPulling = side * dmaF <= 0;

    const currDf = side * dmaF;
    let prevDfPeak = currDf;
    const waveScan = Math.min(s, segLens[idx] - 1);
    for (let k = idx - 1; k > idx - waveScan; k--) {
      if (k < 1 || !finite(maF[k], maF[k - 1], maM[k])) break;
      if (side * (maF[k] - maM[k]) <= 0 && !hadCorrM) break;
      const val = side * (maF[k] - maF[k - 1]);
      if (val > prevDfPeak) prevDfPeak = val;
    }

    let mStalling2Bars = false;
    if (idx >= 3 && segLens[idx] >= 4 && finite(maM[idx - 2], maM[idx - 3], emaM[idx - 2])) {
      const dm0 = side * (maM[idx] - maM[idx - 1]);
      const dm1 = side * (maM[idx - 1] - maM[idx - 2]);
      const dm2 = side * (maM[idx - 2] - maM[idx - 3]);
      const dem0 = side * (emaM[idx] - emaM[idx - 1]);
      const dem1 = side * (emaM[idx - 1] - emaM[idx - 2]);
      if (dm0 < dm1 && dm1 < dm2 && (dem0 <= dem1 || dm0 < 0.55 * dm2)) {
        mStalling2Bars = true;
      }
    }

    let stage;
    if (fPulling || inCorrNow) {
      if (
        inCorrNow &&
        side * dmaF > 0 &&
        side * dma3 > 0 &&
        side * dma5 > 0 &&
        side * (closes[idx] - maM[idx]) > 0 &&
        (gapFmNow > gapFmPrev || side * (demaF - demaM) > 0)
      ) {
        stage = 'Stage3_Buy1_CorridorTurn';
      } else {
        stage = 'Stage2_CorridorPullback';
      }
    } else {
      const dmaFPrev = (idx >= 2 && finite(maF[idx - 2])) ? (maF[idx - 1] - maF[idx - 2]) : dmaF;
      const msRelayExpanding = gapMsNow > 0 && gapMsNow > gapMsPrev;
      const fmReexpanding = (
        gapFmNow > gapFmPrev ||
        (
          hadMa5Pb &&
          ((gapFmNow > 0 && side * (demaF - demaM) > 0) || msRelayExpanding) &&
          side * (dma3 - dma5) > 0 &&
          side * (dmaF - dmaFPrev) > 0
        )
      );
      const s1SlopesOk = (
        aligned5 ||
        (side * dema3 > 0 && side * dma5 > 0 && side * dmaF > 0 && side * dmaM > 0 && sSlopeAligned && gapFmNow > gapFmPrev)
      );
      const fsExpanding = gapFsNow > gapFsPrev || (hadMa5Pb && msRelayExpanding);
      if (aligned5 && (hadPbF || hadCorrM || hadTightFlag) && fmReexpanding) {
        stage = (mStalling2Bars || (currDf < 0.55 * prevDfPeak && !fsExpanding))
          ? 'Stage4_SecondExpDecay'
          : 'Stage3_Buy2_ReCrossResume';
      } else if (s1SlopesOk && gapFsNow > gapFsPrev && gapMsNow > 0) {
        stage = 'Stage1_ImpulseExpand';
      } else if (side * dmaF > 0 && side * dmaM > 0 && gapMsNow > 0) {
        if (currDf < 0.65 * prevDfPeak && gapFmNow < gapFmPrev) stage = 'Stage4_SecondExpDecay';
        else stage = 'Stage4_CruiseOrbit';
      } else {
        stage = 'Stage2_MidPause';
      }
    }

    return {
      triadStr,
      triad: [f, m, s],
      f,
      m,
      s,
      side,
      stage,
      isStandalonePair: false,
      isParallelOrbit: false,
    };
  }

  function evalStandalonePairV4(closes, smas, emas, atrs, segLens, idx, pair, pairTracker) {
    const [f, m] = pair;
    if (idx < m + f || segLens[idx] < m || !finite(atrs[idx]) || atrs[idx] <= 0) return null;
    const maF = smas[f], maM = smas[m], emaF = emas[f], emaM = emas[m], ma3 = smas[3], ma5 = smas[5];
    if (!finite(maF[idx], maF[idx - 1], maM[idx], maM[idx - 1], emaF[idx], emaF[idx - 1], emaM[idx], emaM[idx - 1], ma3[idx], ma3[idx - 1], ma5[idx], ma5[idx - 1])) {
      return null;
    }
    const atr = atrs[idx];
    const rawGap = maF[idx] - maM[idx];
    if (rawGap === 0) return null;
    const side = rawGap > 0 ? 1 : -1;
    const gapFm = side * rawGap;
    const pkGap = pairTracker.side === side ? Number(pairTracker.pkGap || 0) : 0;
    if (pkGap < 0.75 * atr || gapFm < 0.25 * atr) return null;

    if (f === 10 && m === 20 && finite(smas[35][idx], smas[35][idx - 1], smas[60][idx])) {
      if (side * (smas[20][idx] - smas[35][idx]) < 0 && side * (smas[35][idx] - smas[60][idx]) < 0 && side * (smas[35][idx] - smas[35][idx - 1]) < 0) {
        return null;
      }
    }
    if (f === 20 && m === 35 && finite(smas[60][idx], smas[60][idx - 1], smas[120][idx])) {
      if (side * (smas[35][idx] - smas[60][idx]) < 0 && side * (smas[60][idx] - smas[120][idx]) < 0 && side * (smas[60][idx] - smas[60][idx - 1]) < 0) {
        return null;
      }
    }

    const dm = side * (maM[idx] - maM[idx - 1]);
    const dem = side * (emaM[idx] - emaM[idx - 1]);
    const df = side * (maF[idx] - maF[idx - 1]);
    const d3 = side * (ma3[idx] - ma3[idx - 1]);
    const d5 = side * (ma5[idx] - ma5[idx - 1]);
    const gapFmPrev = side * (maF[idx - 1] - maM[idx - 1]);
    if (dm <= 0 || (dem <= 0 && side * (closes[idx] - maM[idx]) < -1.5 * atr)) return null;

    if (df <= 0 || (dem <= 0 && gapFm < gapFmPrev)) {
      return {
        triadStr: `${f}-${m}`,
        triad: [f, m],
        f,
        m,
        s: m,
        side,
        stage: 'Stage2_CorridorPullback',
        isStandalonePair: true,
        isParallelOrbit: false,
      };
    }
    if (dem <= 0) return null;

    const pbSpan = Math.min(f, segLens[idx] - 1);
    let hadPb = false;
    for (let k = idx - pbSpan; k < idx; k++) {
      if (finite(maF[k], maF[k - 1]) && side * (maF[k] - maF[k - 1]) <= 0) { hadPb = true; break; }
    }
    const tauF = Math.max(2, Math.floor((f + 1) / 2));
    let hadTightFlag = pbSpan >= tauF;
    if (hadTightFlag) {
      for (let k = idx - tauF; k < idx; k++) {
        if (!finite(maF[k], maM[k], maF[k - 1], maM[k - 1]) || side * (maF[k] - maM[k]) <= 0 || side * (maF[k] - maM[k]) >= side * (maF[k - 1] - maM[k - 1])) {
          hadTightFlag = false;
          break;
        }
      }
    }
    const fmReexpand = gapFm > gapFmPrev || side * ((emaF[idx] - emaF[idx - 1]) - (emaM[idx] - emaM[idx - 1])) > 0;
    let stage;
    if ((hadPb || hadTightFlag) && d3 > 0 && d5 > 0 && df > 0 && fmReexpand) stage = 'Stage3_Buy2_ReCrossResume';
    else if (d3 > 0 && d5 > 0 && df > 0 && gapFm > gapFmPrev) stage = 'Stage1_ImpulseExpand';
    else stage = 'Stage4_CruiseOrbit';

    return {
      triadStr: `${f}-${m}`,
      triad: [f, m],
      f,
      m,
      s: m,
      side,
      stage,
      isStandalonePair: true,
      isParallelOrbit: false,
    };
  }

  function updateDivTrackersV4(divTrackers, closes, smas, emas, atr, sl, idx) {
    const out = {};
    for (const [f, m, subP] of DIV_PAIRS) {
      const key = `${f}-${m}`;
      const st = divTrackers[key];
      if (
        idx < m + 2 ||
        sl < m + 1 ||
        !finite(
          smas[f][idx], smas[m][idx], smas[f][idx - 1], smas[m][idx - 1],
          emas[f][idx], emas[f][idx - 1], emas[m][idx], emas[m][idx - 1],
          smas[subP][idx], smas[subP][idx - 1], emas[subP][idx], emas[subP][idx - 1],
          atr
        ) ||
        atr <= 0
      ) {
        out[key] = { warn: false, side: 0, retain: 1.0, shrinkStreak: 0, enteredWave2: false };
        continue;
      }
      const rawG = smas[f][idx] - smas[m][idx];
      const ps = rawG > 0 ? 1 : (rawG < 0 ? -1 : 0);
      if (ps === 0) {
        Object.assign(st, { side: 0, pkGap: 0, pkDf: 0, pkDef: 0, sh: 0, sawP: false, w2: false });
        out[key] = { warn: false, side: 0, retain: 1.0, shrinkStreak: 0, enteredWave2: false };
        continue;
      }
      const g = Math.abs(rawG);
      const gPrev = ps * (smas[f][idx - 1] - smas[m][idx - 1]);
      const df = ps * (smas[f][idx] - smas[f][idx - 1]);
      const dm = ps * (smas[m][idx] - smas[m][idx - 1]);
      const def = ps * (emas[f][idx] - emas[f][idx - 1]);
      const dem = ps * (emas[m][idx] - emas[m][idx - 1]);
      const dSub = ps * (smas[subP][idx] - smas[subP][idx - 1]);
      const deSub = ps * (emas[subP][idx] - emas[subP][idx - 1]);
      const cAheadF = ps * (closes[idx] - smas[f][idx]) > 0;

      if (ps !== st.side) {
        Object.assign(st, { side: ps, pkGap: g, pkDf: Math.max(0, df), pkDef: Math.max(0, def), sh: 0, sawP: false, w2: false });
      } else {
        if (g > st.pkGap) st.pkGap = g;
        if (df > st.pkDf) st.pkDf = df;
        if (def > st.pkDef) st.pkDef = def;
        st.sh = g < gPrev ? st.sh + 1 : 0;
        if (st.pkGap >= 0.70 * atr) {
          if (g < gPrev || dSub <= 0) st.sawP = true;
          if (st.sawP && dSub > 0 && deSub > 0 && cAheadF) st.w2 = true;
          if (g >= st.pkGap * 0.98 || (g > gPrev && st.pkDef > 0 && def >= 0.65 * st.pkDef && st.pkDf > 0 && df >= 0.55 * st.pkDf)) {
            st.sawP = false;
            st.w2 = false;
          }
        }
      }
      const retain = st.pkGap > 0 ? g / st.pkGap : 1.0;
      const warn = Boolean(
        st.pkGap >= 0.70 * atr &&
        st.w2 &&
        retain <= 0.55 &&
        (st.sh >= Math.max(3, Math.floor(f / 2)) || retain <= 0.45) &&
        (df < dm || def < dem) &&
        st.pkDf > 0 &&
        df < 0.50 * st.pkDf &&
        st.pkDef > 0 &&
        def < 0.55 * st.pkDef
      );
      out[key] = {
        warn,
        side: ps,
        retain: Math.round(retain * 1e3) / 1e3,
        shrinkStreak: st.sh,
        enteredWave2: Boolean(st.w2),
      };
    }
    return out;
  }

  function evalCascadeV4(closes, smas, emas, segLens, idx, side) {
    if (
      side === 0 ||
      idx < 25 ||
      segLens[idx] < 22 ||
      !finite(
        smas[20][idx], smas[20][idx - 1], smas[20][idx - 2],
        emas[20][idx], emas[20][idx - 1], emas[20][idx - 2],
        smas[10][idx], smas[10][idx - 1], smas[10][idx - 2],
        emas[10][idx], emas[10][idx - 1], emas[10][idx - 2],
        smas[5][idx], smas[5][idx - 1],
        smas[3][idx], smas[3][idx - 1]
      )
    ) {
      return { cascadeState: 'NEUTRAL', cascadeLabel: CASCADE_LABELS.NEUTRAL, decelOnsetIdx: null, slopes: null };
    }

    const d3 = smas[3][idx] - smas[3][idx - 1];
    const d5 = smas[5][idx] - smas[5][idx - 1];
    const d10 = smas[10][idx] - smas[10][idx - 1];
    const d10Prev = smas[10][idx - 1] - smas[10][idx - 2];
    const d20 = smas[20][idx] - smas[20][idx - 1];
    const d20Prev = smas[20][idx - 1] - smas[20][idx - 2];
    const d2_10 = d10 - d10Prev;
    const d2_20 = d20 - d20Prev;
    const de10 = emas[10][idx] - emas[10][idx - 1];
    const d2e10 = de10 - (emas[10][idx - 1] - emas[10][idx - 2]);
    const de20 = emas[20][idx] - emas[20][idx - 1];
    const d2e20 = de20 - (emas[20][idx - 1] - emas[20][idx - 2]);
    const currPush = side * (closes[idx] - closes[idx - 1]);
    const tailDrop20 = segLens[idx] >= 22 ? -side * (closes[idx - 20] - closes[idx - 21]) : 0.0;
    const g10_20 = smas[10][idx] - smas[20][idx];
    const dGap1020 = side * (d10 - d20);

    let slowOk = true;
    for (const p of [35, 60]) {
      if (finite(smas[p][idx], smas[p][idx - 1], emas[p][idx], emas[p][idx - 1])) {
        if (side * (smas[p][idx] - smas[p][idx - 1]) <= 0 || side * (emas[p][idx] - emas[p][idx - 1]) <= 0) {
          slowOk = false;
        }
      }
    }

    const hasMa35 = segLens[idx] >= 35 && finite(smas[35][idx], smas[35][idx - 1]);
    const hasMa35D2 = segLens[idx] >= 37 && finite(
      smas[35][idx], smas[35][idx - 1], smas[35][idx - 2],
      emas[35][idx], emas[35][idx - 1], emas[35][idx - 2]
    );
    const hasMa60 = segLens[idx] >= 60 && finite(smas[60][idx], smas[60][idx - 1]);
    const mature20_35 = !hasMa35 || side * (smas[20][idx] - smas[35][idx]) > 0;
    const ma20DecelNow = side * de20 > 0 && side * d2e20 < 0 && side * d2_20 < 0;

    const d35 = hasMa35 ? (smas[35][idx] - smas[35][idx - 1]) : 0;
    const d2_35 = hasMa35D2 ? (d35 - (smas[35][idx - 1] - smas[35][idx - 2])) : 0;
    const de35 = hasMa35D2 ? (emas[35][idx] - emas[35][idx - 1]) : 0;
    const d2e35 = hasMa35D2 ? (de35 - (emas[35][idx - 1] - emas[35][idx - 2])) : 0;

    let recentDecelIdx = null;
    for (let j = Math.max(25, idx - 3); j < idx; j++) {
      if (segLens[j] < 22 || !finite(emas[20][j], emas[20][j - 1], emas[20][j - 2])) continue;
      const je20 = emas[20][j] - emas[20][j - 1];
      const j2e20 = je20 - (emas[20][j - 1] - emas[20][j - 2]);
      if (side * je20 > 0 && side * j2e20 < 0) recentDecelIdx = j;
    }

    const counterSide = -side;
    const ma35DecelShift = hasMa35D2 && (
      side * de35 <= 0 ||
      side * d2_35 < -Math.abs(d35) * 0.02 ||
      side * d2e35 < -Math.abs(de35) * 0.02
    );
    const arcFailedShift = (
      hasMa35D2 &&
      hasMa60 &&
      side * (smas[20][idx] - smas[35][idx]) > 0 &&
      side * (smas[35][idx] - smas[60][idx]) > 0 &&
      side * d35 > 0 &&
      side * g10_20 < 0 &&
      counterSide * d20 > 0 &&
      counterSide * de20 > 0 &&
      counterSide * d2_20 < 0 &&
      counterSide * d2e20 < 0 &&
      ma35DecelShift
    );
    const ma35SupportArc = hasMa35D2 && (
      (side * d35 >= 0 && side * de35 >= 0) ||
      (side * de35 > 0 && side * d2_35 > 0 && side * d2e35 > 0)
    );
    const fastWeakeningForC = side * d5 < side * d10 && (
      side * d5 <= 0 || side * (closes[idx] - smas[5][idx]) <= 0
    );

    let cas = 'NEUTRAL';
    if (arcFailedShift) {
      cas = 'STATE_ARC_FAILED_SHIFT';
    } else if (
      mature20_35 &&
      side * d10 <= 0 &&
      side * d5 <= 0 &&
      (side * d2e20 < 0 || side * d20 <= 0 || side * g10_20 <= 0)
    ) {
      cas = 'STATE_C_MA10_REVERSED';
    } else if (side * g10_20 > 0) {
      if (
        hasMa35 &&
        side * (smas[20][idx] - smas[35][idx]) <= 0 &&
        side * d20 > 0 &&
        side * de20 > 0 &&
        !ma20DecelNow &&
        side * d2e20 >= 0 &&
        ma35SupportArc
      ) {
        cas = 'STATE_ARC_BUILD';
      } else if (
        mature20_35 &&
        fastWeakeningForC &&
        (side * d5 <= 0 || side * d3 < side * d5) &&
        side * d2_10 < 0 &&
        (side * d2e20 < 0 || side * d2_20 < 0) &&
        dGap1020 < 0
      ) {
        cas = 'STATE_C_CASCADE_DECEL';
      } else if (mature20_35) {
        const b1 = ma20DecelNow && (
          (side * d5 > 0 && side * d10 > 0 && side * d2_10 > 0) ||
          (side * d10 > side * d20 && side * d3 > 0 && side * d5 > 0 && (side * d3 > side * d5 || side * d5 > side * d10))
        );
        const prevDe20 = emas[20][idx - 1] - emas[20][idx - 2];
        const prevD2e20 = (idx >= 26 && finite(emas[20][idx - 3])) ? (prevDe20 - (emas[20][idx - 2] - emas[20][idx - 3])) : 0;
        const justResumed = side * prevDe20 > 0 && side * prevD2e20 < 0 && side * d10Prev > 0;
        const b2 = (
          side * de20 > 0 &&
          side * d2e20 > 0 &&
          side * d5 > 0 &&
          side * d2_10 > 0 &&
          side * d3 > side * d5 &&
          ((recentDecelIdx !== null && dGap1020 < 0 && side * d2_10 > side * d2_20) || (justResumed && side * d10 > side * d20))
        );
        if (b1 || b2) cas = 'STATE_B_SLOW_THEN_FAST';
        else if (
          (side * d10 <= 0 || side * d2_10 < 0 || (dGap1020 < 0 && side * d10 < side * d20)) &&
          side * d20 > 0 &&
          side * de20 > 0 &&
          side * d2e20 >= 0 &&
          slowOk
        ) {
          cas = 'STATE_A_FAST_SLOW_UP';
        }
      }
    }

    let onset = null;
    if (cas !== 'NEUTRAL') {
      onset = idx;
      const lb = Math.max(25, idx - 20);
      for (let j = idx; j >= lb; j--) {
        if (segLens[j] < 22 || !finite(smas[10][j], smas[10][j - 2], emas[20][j], emas[20][j - 2])) break;
        const jd2_10 = (smas[10][j] - smas[10][j - 1]) - (smas[10][j - 1] - smas[10][j - 2]);
        const jd2e20 = (emas[20][j] - emas[20][j - 1]) - (emas[20][j - 1] - emas[20][j - 2]);
        const jd10 = smas[10][j] - smas[10][j - 1];
        if (side * jd2e20 < 0 || side * jd2_10 < 0 || side * jd10 <= 0) onset = j;
        else break;
      }
      if (cas === 'STATE_B_SLOW_THEN_FAST' && recentDecelIdx !== null) onset = Math.min(onset, recentDecelIdx);
    }

    return {
      cascadeState: cas,
      cascadeLabel: CASCADE_LABELS[cas],
      decelOnsetIdx: onset,
      slopes: {
        d3: round4(d3), d5: round4(d5), d10: round4(d10), d20: round4(d20),
        d2_10: round4(d2_10), d2_20: round4(d2_20), d_ema10: round4(de10), d2_ema10: round4(d2e10),
        d_ema20: round4(de20), d2_ema20: round4(d2e20), d_gap10_20: round4(dGap1020),
        curr_push: round4(currPush), tail_drop_20: round4(tailDrop20),
      },
    };
  }

  function projectNextBarV4(closes, smas, emas, atrs, segLens, idx, side, periods) {
    if (!Array.isArray(periods) || periods.length < 2) return null;
    const f = Number(periods[0]);
    const m = Number(periods[1]);
    const s = Number(periods[periods.length - 1]);
    if (side === 0 || idx < s || segLens[idx] < s + 1) return null;
    const smaF = smas[f]?.[idx], emaF = emas[f]?.[idx];
    const cNow = closes[idx], atrRaw = atrs[idx];
    const cDropF = closes[idx + 1 - f], cPrevDropF = closes[idx - f];
    const cDropM = closes[idx + 1 - m], cDropS = closes[idx + 1 - s];
    if (!finite(smaF, emaF, cNow, atrRaw, cDropF, cPrevDropF, cDropM, cDropS)) return null;

    const atrNow = Math.max(atrRaw, 1e-9);
    const pKeepSmaF = cDropF;
    const pKeepEmaF = emaF;
    const pAboveSmaF = smaF;
    const pKeepFStrict = side > 0 ? Math.max(pKeepSmaF, pKeepEmaF) : Math.min(pKeepSmaF, pKeepEmaF);
    const pAccelF = cNow + (cDropF - cPrevDropF);
    const pExpandFm = (m * cDropF - f * cDropM) / (m - f);
    const pExpandFs = s !== f ? (s * cDropF - f * cDropS) / (s - f) : pExpandFm;
    const pKeepSmaS = cDropS;
    const op = side > 0 ? '>' : '<';

    return {
      triadLabel: periods.join('-'),
      op,
      pKeepSma: round4(pKeepSmaF),
      pKeepEma: round4(pKeepEmaF),
      pAboveSma: round4(pAboveSmaF),
      pKeep: round4(pKeepFStrict),
      pAccel: round4(pAccelF),
      pExpandFm: round4(pExpandFm),
      pExpand: round4(pExpandFs),
      pKeepS: round4(pKeepSmaS),
      cushKeep: round2(side * (cNow - pKeepFStrict) / atrNow),
      cushKeepSma: round2(side * (cNow - pKeepSmaF) / atrNow),
      cushKeepEma: round2(side * (cNow - pKeepEmaF) / atrNow),
      cushAccel: round2(side * (cNow - pAccelF) / atrNow),
      cushExpFm: round2(side * (cNow - pExpandFm) / atrNow),
      cushExp: round2(side * (cNow - pExpandFs) / atrNow),
      cushKeepS: round2(side * (cNow - pKeepSmaS) / atrNow),
      atr: round4(atrNow),
    };
  }

  function composeRowDisplayV4(hasStage3, prevHasStage3, stage3Stage, stage, cascadeState, waveDecayState = 'NONE', overlapCount = 0, highlightTriad = 'NONE', isStandalonePair = false) {
    const s3Num = stage3Stage === 'Stage3_Buy1_CorridorTurn' ? '①' : (stage3Stage === 'Stage3_Buy2_ReCrossResume' ? '②' : '');
    const isOrbit = stage === 'Stage4_ParallelOrbit';
    const orbShort = overlapCount >= 2 ? `🟦轨·${overlapCount}重` : '🟦轨道';
    const orbCompact = overlapCount >= 2 ? `🟦轨${overlapCount}` : '🟦轨';

    let kind = 'NEUTRAL';
    if (hasStage3) kind = 'STAGE3';
    else if (waveDecayState === 'WAVE2_DECAY_20_35') kind = 'MACRO_DECAY';
    else if (waveDecayState === 'WAVE2_DECAY_10_20') kind = 'WAVE2_DECAY';
    else if (cascadeState === 'STATE_C_MA10_REVERSED' || cascadeState === 'STATE_C_CASCADE_DECEL') kind = 'STATE_C';
    else if (isOrbit) kind = 'ORBIT';
    else if (cascadeState === 'STATE_ARC_FAILED_SHIFT') kind = 'ARC_FAILED';
    else if (cascadeState === 'STATE_ARC_BUILD') kind = 'ARC_BUILD';
    else if (cascadeState === 'STATE_B_SLOW_THEN_FAST') kind = 'STATE_B';
    else if (cascadeState === 'STATE_A_FAST_SLOW_UP') kind = 'STATE_A';
    else if (stage === 'Stage2_CorridorPullback') kind = 'STAGE2';
    else if (stage === 'Stage1_ImpulseExpand') kind = 'STAGE1';
    else if (stage === 'Stage4_CruiseOrbit') kind = 'CRUISE';
    else if (waveDecayState === 'WAVE2_HANDOVER_5_10') kind = 'HANDOVER_5_10';

    let badge = '';
    if (hasStage3 && waveDecayState === 'WAVE2_DECAY_20_35') badge = `🚀S3${s3Num}+🛑20×35`;
    else if (hasStage3 && waveDecayState === 'WAVE2_DECAY_10_20') badge = `🚀S3${s3Num}+🟠10×20`;
    else if (hasStage3 && isOrbit && cascadeState === 'STATE_B_SLOW_THEN_FAST') badge = `${orbCompact}+🚀S3${s3Num}+🟠B`;
    else if (hasStage3 && isOrbit && cascadeState === 'STATE_C_MA10_REVERSED') badge = `${orbCompact}+🚀S3${s3Num}+🔴10逆`;
    else if (hasStage3 && isOrbit && cascadeState === 'STATE_C_CASCADE_DECEL') badge = `${orbCompact}+🚀S3${s3Num}+🔴C`;
    else if (hasStage3 && isOrbit) badge = `${orbCompact}+🚀S3${s3Num}`;
    else if (hasStage3 && cascadeState === 'STATE_B_SLOW_THEN_FAST') badge = `🚀S3${s3Num}+🟠B`;
    else if (hasStage3 && cascadeState === 'STATE_C_MA10_REVERSED') badge = `🚀S3${s3Num}+🔴10逆`;
    else if (hasStage3 && cascadeState === 'STATE_C_CASCADE_DECEL') badge = `🚀S3${s3Num}+🔴C`;
    else if (hasStage3) badge = `🚀S3${s3Num}`;
    else if (waveDecayState === 'WAVE2_DECAY_20_35') badge = '🛑20×35衰';
    else if (waveDecayState === 'WAVE2_DECAY_10_20') badge = '🟠10×20背离';
    else if (cascadeState === 'STATE_C_MA10_REVERSED') badge = '🔴10逆';
    else if (cascadeState === 'STATE_C_CASCADE_DECEL') badge = '🔴C';
    else if (isOrbit) badge = cascadeState === 'STATE_A_FAST_SLOW_UP' ? '' : orbShort;
    else if (cascadeState === 'STATE_ARC_FAILED_SHIFT') badge = '⚠️35缓·转35-60';
    else if (cascadeState === 'STATE_ARC_BUILD') badge = '🟣成弧';
    else if (cascadeState === 'STATE_B_SLOW_THEN_FAST') badge = '🟠B';
    else if (waveDecayState === 'WAVE2_HANDOVER_5_10') badge = '🔄5×10移交';
    else if (stage === 'Stage1_ImpulseExpand' && overlapCount >= 2) badge = `🟢S1·${overlapCount}重`;

    let fullBadge = badge || (KIND_META[kind] ? KIND_META[kind].label : '');
    if (isOrbit) {
      if (hasStage3) fullBadge = `${badge}·${highlightTriad}`;
      else if (waveDecayState === 'WAVE2_DECAY_20_35' || waveDecayState === 'WAVE2_DECAY_10_20' || cascadeState.startsWith('STATE_C')) {
        fullBadge = `${badge}·${orbShort}`;
      } else {
        fullBadge = `${orbShort}·${highlightTriad}`;
      }
    } else if (isStandalonePair && highlightTriad && highlightTriad !== 'NONE') {
      fullBadge = `${fullBadge}·双线${highlightTriad}`;
    } else if (overlapCount >= 2 && highlightTriad && highlightTriad !== 'NONE') {
      if (hasStage3) fullBadge = `${badge}·${highlightTriad}重叠`;
      else if (cascadeState === 'NEUTRAL' && waveDecayState === 'NONE' && stage === 'Stage1_ImpulseExpand') fullBadge = `🟢S1·${highlightTriad}重叠`;
      else if (cascadeState === 'NEUTRAL' && waveDecayState === 'NONE' && stage === 'Stage2_CorridorPullback') fullBadge = `🔵S2·${highlightTriad}重叠`;
    }

    const freshS3 = hasStage3 && !prevHasStage3;
    const dangerS3 = hasStage3 && (
      cascadeState === 'STATE_B_SLOW_THEN_FAST' ||
      cascadeState.startsWith('STATE_C') ||
      waveDecayState === 'WAVE2_DECAY_20_35' ||
      waveDecayState === 'WAVE2_DECAY_10_20'
    );
    let pillPriority = 3;
    if (freshS3 || dangerS3) pillPriority = 0;
    else if (cascadeState.startsWith('STATE_C') || waveDecayState === 'WAVE2_DECAY_20_35' || waveDecayState === 'WAVE2_DECAY_10_20' || (isOrbit && overlapCount >= 2)) pillPriority = 1;
    else if (cascadeState === 'STATE_B_SLOW_THEN_FAST' || cascadeState === 'STATE_ARC_FAILED_SHIFT' || isOrbit || (kind === 'STAGE1' && overlapCount >= 2)) pillPriority = 2;

    return { kind, badge, fullBadge, overlapCount, pillPriority };
  }

  function* analyzeSeriesTimelineV4Chunked(bars) {
    const n = Array.isArray(bars) ? bars.length : 0;
    if (n === 0) return { bars: [], smas: {}, emas: {}, rows: [], byTime: new Map(), inflections: [] };

    const closes = new Array(n);
    for (let i = 0; i < n; i++) {
      if (i && i % 512 === 0) yield;
      closes[i] = Number(bars[i].close);
    }
    const segLens = yield* segmentLengthsChunked(bars);
    const smas = {};
    const emas = {};
    for (const p of MA_PERIODS) {
      smas[p] = yield* computeSmaV3Chunked(closes, p, segLens);
      emas[p] = yield* computeEmaV3Chunked(closes, p, segLens);
    }
    const atrs = yield* computeAtrV3Chunked(bars, segLens, 14);
    const pairPeaks = {
      '10-20': { side: 0, pkGap: 0 },
      '20-35': { side: 0, pkGap: 0 },
    };
    const divTrackers = {
      '5-10': { side: 0, pkGap: 0, pkDf: 0, pkDef: 0, sh: 0, sawP: false, w2: false },
      '10-20': { side: 0, pkGap: 0, pkDf: 0, pkDef: 0, sh: 0, sawP: false, w2: false },
      '20-35': { side: 0, pkGap: 0, pkDf: 0, pkDef: 0, sh: 0, sawP: false, w2: false },
    };
    const orbitTrackers = {
      '20-35': { side: 0, run: 0 },
      '35-50': { side: 0, run: 0 },
      '50-60': { side: 0, run: 0 },
    };

    const rows = new Array(n);
    const byTime = new Map();
    const inflections = [];
    let prevPillSig = '';
    let maxOrbitInflectionLevel = 0;

    for (let i = 0; i < n; i++) {
      if (i && i % 32 === 0) yield;
      const bar = bars[i];
      const sl = segLens[i];
      const atr = atrs[i];
      if (sl === 1) {
        for (const k of Object.keys(pairPeaks)) Object.assign(pairPeaks[k], { side: 0, pkGap: 0 });
        for (const k of Object.keys(divTrackers)) Object.assign(divTrackers[k], { side: 0, pkGap: 0, pkDf: 0, pkDef: 0, sh: 0, sawP: false, w2: false });
        for (const k of Object.keys(orbitTrackers)) Object.assign(orbitTrackers[k], { side: 0, run: 0 });
      }
      for (const [f, m] of STANDALONE_PAIRS) {
        const pst = pairPeaks[`${f}-${m}`];
        if (i >= 1 && sl >= m && finite(smas[f][i], smas[m][i])) {
          const rawG = smas[f][i] - smas[m][i];
          const ps = rawG > 0 ? 1 : (rawG < 0 ? -1 : 0);
          if (ps === 0) { pst.side = 0; pst.pkGap = 0; }
          else if (ps !== pst.side) { pst.side = ps; pst.pkGap = Math.abs(rawG); }
          else { pst.pkGap = Math.max(pst.pkGap, Math.abs(rawG)); }
        }
      }
      const curDivs = updateDivTrackersV4(divTrackers, closes, smas, emas, atr, sl, i);
      const orbitInfo = updateOrbitTrackersV4(orbitTrackers, closes, smas, emas, atr, sl, i);

      if (i < 25 || sl < 20 || !finite(smas[20][i], smas[20][i - 1], emas[20][i], emas[20][i - 1])) {
        const emptyRow = {
          version: 'v4',
          index: i,
          time: bar.time,
          close: round4(closes[i]),
          atr: Number.isFinite(atr) ? round4(atr) : 0.0,
          kind: 'NEUTRAL',
          badge: '',
          fullBadge: '',
          pillPriority: 9,
          side: 0,
          triad: [10, 20, 35],
          active_triad: '10-20-35',
          overlapTriads: [],
          overlapCount: 0,
          highlightPeriods: [],
          highlightTriad: 'NONE',
          wideCorridor: { pair: 'NONE', widthAtr: 0.0, dGapAtr: 0.0, expanding: false, isWide: false },
          stage: 'INSUFFICIENT',
          hasStage3: false,
          stage3Triad: null,
          stage3Stage: null,
          stage3Triads: [],
          cascadeState: 'NEUTRAL',
          cascadeLabel: CASCADE_LABELS.NEUTRAL,
          waveDecayState: 'NONE',
          waveDecayLabel: WAVE_DECAY_LABELS.NONE,
          pairDivergences: {},
          isStandalonePair: false,
          isParallelOrbit: false,
          orbitPairs: [],
          opposingMacroMa: null,
          decelOnsetIdx: null,
          maRelation: 'NEUTRAL',
          nStar: 0,
          maxBrokenCarrierDepth: 0,
          slopes: null,
          proj: null,
        };
        rows[i] = emptyRow;
        byTime.set(String(bar.time), emptyRow);
        prevPillSig = '';
        maxOrbitInflectionLevel = 0;
        continue;
      }

      const tRes = TRIADS.map(t => evalTriadAtV4(closes, smas, emas, atrs, segLens, i, t));
      const stByTriad = {};
      for (const st of tRes) stByTriad[st.triadStr] = st;
      const macroSide = computeMacroSideV3(smas, emas, i);

      const orderedCandidates = [stByTriad['5-10-20']];
      const st102035 = stByTriad['10-20-35'];
      if (['INSUFFICIENT_DATA', 'NO_CARRIER', 'CARRIER_WAVERING'].includes(st102035.stage)) {
        const p1020 = evalStandalonePairV4(closes, smas, emas, atrs, segLens, i, [10, 20], pairPeaks['10-20']);
        if (p1020) orderedCandidates.push(p1020);
      }
      orderedCandidates.push(st102035);

      const st203560 = stByTriad['20-35-60'];
      if (['INSUFFICIENT_DATA', 'NO_CARRIER', 'CARRIER_WAVERING'].includes(st203560.stage)) {
        const p2035 = evalStandalonePairV4(closes, smas, emas, atrs, segLens, i, [20, 35], pairPeaks['20-35']);
        if (p2035) orderedCandidates.push(p2035);
      }
      orderedCandidates.push(st203560);
      orderedCandidates.push(stByTriad['35-60-120']);

      const div5Pre = curDivs['5-10'];
      if (div5Pre && div5Pre.warn && stByTriad['5-10-20'].side === div5Pre.side && String(stByTriad['5-10-20'].stage).startsWith('Stage3')) {
        stByTriad['5-10-20'].stage = 'Stage4_SecondExpDecay';
      }

      const fastMidAligned = orderedCandidates.some(
        c => c.triadStr !== '35-60-120' && c.side === macroSide && STAGE_PRIORITY_V4.includes(c.stage)
      );
      const searchPool = (macroSide !== 0 && fastMidAligned)
        ? orderedCandidates.filter(c => !(c.triadStr === '35-60-120' && c.side !== macroSide))
        : orderedCandidates;

      let active = null;
      for (const stName of STAGE_PRIORITY_V4) {
        const hit = searchPool.find(x => x.stage === stName);
        if (hit) { active = { ...hit }; break; }
      }
      if (!active) {
        active = { triadStr: '10-20-35', triad: [10, 20, 35], f: 10, m: 20, s: 35, side: macroSide, stage: 'Chop_NoCarrier', isStandalonePair: false, isParallelOrbit: false };
      }

      const orbitActive = orbitInfo.count >= 1;
      const orbitPairs = orbitActive ? orbitInfo.pairs.slice() : [];
      const side = orbitActive ? Number(orbitInfo.side) : Number(active.side || macroSide);
      let actStage = orbitActive ? 'Stage4_ParallelOrbit' : active.stage;
      const actPeriods = orbitActive ? orbitInfo.periods.slice() : active.triad.slice();
      const isStandalonePair = orbitActive ? false : Boolean(active.isStandalonePair);
      const isParallelOrbit = orbitActive;

      const div20 = curDivs['20-35'];
      const div10 = curDivs['10-20'];
      const div5 = curDivs['5-10'];
      let waveDecayState = 'NONE';
      if (side !== 0) {
        if (div20?.warn && div20.side === side) waveDecayState = 'WAVE2_DECAY_20_35';
        else if (div10?.warn && div10.side === side) waveDecayState = 'WAVE2_DECAY_10_20';
        else if (div5?.warn && div5.side === side && !orbitActive) {
          if (active.triadStr === '5-10-20' || ['Stage2_CorridorPullback', 'Stage2_MidPause', 'Stage4_SecondExpDecay', 'Chop_NoCarrier'].includes(actStage)) {
            waveDecayState = 'WAVE2_HANDOVER_5_10';
          }
        }
      }

      if (waveDecayState === 'WAVE2_DECAY_20_35') {
        for (const c of orderedCandidates) {
          if (['5-10-20', '10-20', '10-20-35', '20-35', '20-35-60'].includes(c.triadStr) && String(c.stage).startsWith('Stage3')) {
            c.stage = 'Stage4_SecondExpDecay';
          }
        }
        if (!orbitActive && String(actStage).startsWith('Stage3')) actStage = 'Stage4_SecondExpDecay';
      } else if (waveDecayState === 'WAVE2_DECAY_10_20') {
        for (const c of orderedCandidates) {
          if (['5-10-20', '10-20', '10-20-35'].includes(c.triadStr) && String(c.stage).startsWith('Stage3')) {
            c.stage = 'Stage4_SecondExpDecay';
          }
        }
        if (!orbitActive && ['5-10-20', '10-20', '10-20-35'].includes(active.triadStr) && String(actStage).startsWith('Stage3')) {
          actStage = 'Stage4_SecondExpDecay';
        }
      }

      const { nStar, maxBroken } = computeDepthsForSideV3(smas, emas, i, side);
      const s3Hits = orderedCandidates.filter(x => x.side === side && (x.stage === 'Stage3_Buy1_CorridorTurn' || x.stage === 'Stage3_Buy2_ReCrossResume'));
      const hasStage3 = s3Hits.length > 0;
      const primaryS3 = s3Hits[0] || null;

      const casInfo = evalCascadeV4(closes, smas, emas, segLens, i, side);
      if ((waveDecayState === 'WAVE2_DECAY_10_20' || waveDecayState === 'WAVE2_DECAY_20_35') && casInfo.cascadeState === 'STATE_A_FAST_SLOW_UP') {
        casInfo.cascadeState = 'NEUTRAL';
        casInfo.cascadeLabel = CASCADE_LABELS.NEUTRAL;
      }

      const prevHasStage3 = i > 0 ? Boolean(rows[i - 1]?.hasStage3) : false;
      let displayPeriods = actPeriods.slice();
      if (!orbitActive) {
        if (
          casInfo.cascadeState === 'STATE_ARC_FAILED_SHIFT' &&
          (active.triadStr === '5-10-20' || active.triadStr === '10-20-35' || actStage === 'Chop_NoCarrier')
        ) {
          displayPeriods = [20, 35, 60];
        } else if (!hasStage3 && casInfo.cascadeState === 'STATE_ARC_BUILD') {
          displayPeriods = [10, 20, 35];
        }
      }
      const displayTriadStr = displayPeriods.join('-');

      let opposingMacroMa = null;
      if (side !== 0 && finite(smas[120][i], smas[120][i - 1], emas[120][i], emas[120][i - 1])) {
        if (side * (smas[120][i] - smas[120][i - 1]) < 0 && side * (emas[120][i] - emas[120][i - 1]) < 0) {
          opposingMacroMa = 120;
        }
      }

      let overlapTriads = [];
      let highlightPeriods = [];
      let highlightTriad = 'NONE';
      let overlapCount = 0;
      if (side !== 0) {
        if (orbitActive) {
          overlapTriads = orbitPairs.slice();
          highlightPeriods = actPeriods.slice();
          highlightTriad = displayTriadStr;
          overlapCount = orbitPairs.length;
        } else {
          if (
            casInfo.cascadeState === 'STATE_ARC_FAILED_SHIFT' ||
            (!hasStage3 && casInfo.cascadeState === 'STATE_ARC_BUILD') ||
            isStandalonePair
          ) {
            overlapTriads = [displayTriadStr];
          } else {
            let targetStages;
            if (hasStage3) targetStages = ['Stage3_Buy1_CorridorTurn', 'Stage3_Buy2_ReCrossResume', 'Stage1_ImpulseExpand'];
            else if (actStage === 'Stage1_ImpulseExpand' || actStage === 'Stage2_CorridorPullback') targetStages = ['Stage1_ImpulseExpand', 'Stage2_CorridorPullback'];
            else targetStages = [actStage];
            overlapTriads = orderedCandidates
              .filter(st => !st.isStandalonePair && Number(st.side || 0) === side && targetStages.includes(st.stage))
              .map(st => st.triadStr);
            if (displayTriadStr !== 'NONE' && !overlapTriads.includes(displayTriadStr)) overlapTriads.push(displayTriadStr);
          }
          const periodSet = new Set();
          for (const ts of overlapTriads) for (const pStr of ts.split('-')) periodSet.add(Number(pStr));
          highlightPeriods = periodSet.size ? Array.from(periodSet).sort((a, b) => a - b) : displayPeriods.slice();
          highlightTriad = highlightPeriods.join('-');
          overlapCount = overlapTriads.length;
        }
      }

      let wideCorridor = { pair: 'NONE', widthAtr: 0.0, dGapAtr: 0.0, expanding: false, isWide: false };
      if (side !== 0 && Number.isFinite(atr) && atr > 0) {
        let bestW = -1.0;
        for (const [p1, p2] of [[10, 20], [20, 35], [35, 60]]) {
          if (!finite(smas[p1][i], smas[p2][i], smas[p1][i - 1], smas[p2][i - 1], emas[p2][i], emas[p2][i - 1])) continue;
          const gapPairNow = side * (smas[p1][i] - smas[p2][i]);
          const demaSlow = emas[p2][i] - emas[p2][i - 1];
          if (gapPairNow > 0 && side * demaSlow > 0) {
            const gapPairPrev = side * (smas[p1][i - 1] - smas[p2][i - 1]);
            const wAtr = gapPairNow / atr;
            const dgAtr = (gapPairNow - gapPairPrev) / atr;
            const expPair = dgAtr > 0;
            const isW = Boolean(wAtr >= 0.5 || (wAtr >= 0.25 && expPair && dgAtr >= 0.04));
            if (wAtr > bestW) {
              bestW = wAtr;
              wideCorridor = { pair: `${p1}-${p2}`, widthAtr: round4(wAtr), dGapAtr: round4(dgAtr), expanding: Boolean(expPair), isWide: isW };
            }
          }
        }
      }

      const disp = composeRowDisplayV4(
        hasStage3,
        prevHasStage3,
        primaryS3 ? primaryS3.stage : null,
        actStage,
        casInfo.cascadeState,
        waveDecayState,
        overlapCount,
        highlightTriad,
        isStandalonePair
      );
      const proj = side !== 0 ? projectNextBarV4(closes, smas, emas, atrs, segLens, i, side, displayPeriods) : null;

      const row = {
        version: 'v4',
        index: i,
        time: bar.time,
        close: round4(closes[i]),
        atr: round4(atr),
        kind: disp.kind,
        badge: disp.badge,
        fullBadge: disp.fullBadge,
        pillPriority: disp.pillPriority,
        cascadeState: casInfo.cascadeState,
        cascadeLabel: casInfo.cascadeLabel,
        waveDecayState,
        waveDecayLabel: WAVE_DECAY_LABELS[waveDecayState],
        pairDivergences: curDivs,
        isStandalonePair,
        isParallelOrbit,
        orbitPairs,
        opposingMacroMa,
        decelOnsetIdx: casInfo.decelOnsetIdx,
        maRelation: casInfo.cascadeState,
        side,
        triad: displayPeriods,
        active_triad: displayTriadStr,
        overlapTriads,
        overlapCount,
        highlightPeriods,
        highlightTriad,
        wideCorridor,
        stage: actStage,
        hasStage3,
        stage3Triad: primaryS3 ? primaryS3.triadStr : null,
        stage3Stage: primaryS3 ? primaryS3.stage : null,
        stage3Triads: s3Hits.map(x => x.triadStr),
        nStar,
        maxBrokenCarrierDepth: maxBroken,
        slopes: casInfo.slopes,
        proj,
      };
      rows[i] = row;
      byTime.set(String(bar.time), row);

      if (actStage !== 'Stage4_ParallelOrbit') maxOrbitInflectionLevel = 0;
      const pillSig = disp.badge
        ? `${row.hasStage3 ? row.stage3Stage : (disp.kind === 'STAGE1' ? `S1_${overlapCount}` : (disp.kind === 'ORBIT' ? `ORBIT_${overlapCount}` : ''))}|${row.cascadeState}|${row.waveDecayState}`
        : '';
      if (disp.kind === 'ORBIT') {
        if (disp.badge && overlapCount > maxOrbitInflectionLevel) {
          inflections.push(row);
          maxOrbitInflectionLevel = overlapCount;
        }
      } else if (pillSig && pillSig !== prevPillSig) {
        inflections.push(row);
      }
      prevPillSig = pillSig;
    }

    return { bars, smas, emas, rows, byTime, inflections };
  }

  function analyzeSeriesTimeline(bars, opts = {}) {
    if (opts && opts.version === 'v3') return analyzeSeriesTimelineV3(bars);
    const job = analyzeSeriesTimelineV4Chunked(bars);
    let step;
    do { step = job.next(); } while (!step.done);
    return step.value;
  }

  const ASYNC_TIMELINE_THRESHOLD = 2000;
  let timelineGeneration = 0;
  let pendingTimeline = null;
  let cachedBars = null;
  let deferredFocus = null;

  function cancelTimeline() {
    timelineGeneration++;
    pendingTimeline = null;
  }

  function timelineIdentity(bars, ver, ui) {
    const tail = bars[bars.length - 1];
    return `${ver}|${ui.currentContractId?.() || ''}|${ui.currentTimeframe?.() || ''}|${bars.length}|${tail?.time}|${tail?.open}|${tail?.high}|${tail?.low}|${tail?.close}|${tail?.gap_before}`;
  }

  function timelineWanted() { return isOverlayEnabled() || state.panelOpen; }

  function ensureTimeline() {
    const ui = root.ResearchUI;
    const bars = ui?.mainBars?.() || [];
    if (!bars.length || !timelineWanted()) {
      cancelTimeline();
      state.cachedKey = '';
      state.cachedTimeline = null;
      cachedBars = null;
      return null;
    }
    const ver = state.matrixVersion === 'v3' ? 'v3' : 'v4';
    const key = timelineIdentity(bars, ver, ui);
    if (cachedBars === bars && state.cachedKey === key && state.cachedTimeline) return state.cachedTimeline;
    if (pendingTimeline && pendingTimeline.bars === bars && pendingTimeline.key === key) return null;
    cancelTimeline();
    state.cachedKey = '';
    state.cachedTimeline = null;
    cachedBars = null;
    if (ver !== 'v4' || bars.length < ASYNC_TIMELINE_THRESHOLD) {
      state.cachedTimeline = analyzeSeriesTimeline(bars, { version: ver });
      state.cachedKey = key;
      cachedBars = bars;
      return state.cachedTimeline;
    }
    const generation = timelineGeneration;
    const job = analyzeSeriesTimelineV4Chunked(bars);
    pendingTimeline = { bars, key, generation };
    const valid = () => generation === timelineGeneration && timelineWanted() &&
      ui.mainBars?.() === bars && timelineIdentity(bars, state.matrixVersion === 'v3' ? 'v3' : 'v4', ui) === key;
    const run = () => {
      if (!valid()) { if (generation === timelineGeneration) cancelTimeline(); return; }
      const now = () => (root.performance?.now?.() ?? Date.now());
      const deadline = now() + 8;
      let step;
      do { step = job.next(); } while (!step.done && now() < deadline);
      if (!valid()) { if (generation === timelineGeneration) cancelTimeline(); return; }
      if (!step.done) { setTimeout(run, 0); return; }
      pendingTimeline = null;
      state.cachedKey = key;
      state.cachedTimeline = step.value;
      cachedBars = bars;
      if (deferredFocus && state.focusRange && String(state.lockedTime) === String(deferredFocus.start) &&
          String(state.focusRange.startTime) === String(deferredFocus.start) && String(state.focusRange.endTime) === String(deferredFocus.end)) {
        const resolved = resolveFocusPillTime(deferredFocus.start, deferredFocus.end);
        state.lockedTime = resolved == null ? null : Number(resolved);
        if (resolved != null) ui.jumpChartToTime?.(resolved);
      }
      deferredFocus = null;
      drawOverlay();
      if (state.panelOpen) renderMatrixPanel();
    };
    // Two frames allow the chart to paint before any full-history analysis starts.
    const afterPaint = () => setTimeout(run, 0);
    if (typeof root.requestAnimationFrame === 'function') root.requestAnimationFrame(() => root.requestAnimationFrame(afterPaint));
    else setTimeout(afterPaint, 0);
    return null;
  }

  function visibleIndexBounds(ts, bars) {
    const range = ts.getVisibleRange?.();
    const from = range?.from, to = range?.to;
    if (typeof from !== 'number' || typeof to !== 'number' || !Number.isFinite(from) || !Number.isFinite(to) || from > to) return [0, bars.length];
    const bound = (value, upper) => {
      let lo = 0, hi = bars.length;
      while (lo < hi) { const mid = (lo + hi) >>> 1; const t = Number(bars[mid].time); if (t < value || (upper && t === value)) lo = mid + 1; else hi = mid; }
      return lo;
    };
    return [Math.max(0, bound(from, false) - 2), Math.min(bars.length, bound(to, true) + 2)];
  }

  function lowerBoundRowIndex(rows, index) {
    let lo = 0, hi = rows.length;
    while (lo < hi) { const mid = (lo + hi) >>> 1; if (rows[mid].index < index) lo = mid + 1; else hi = mid; }
    return lo;
  }

  function isOverlayEnabled() {
    const cb = $('showDynamicStateOnChart');
    return !cb || cb.checked !== false;
  }

  function barNoteKey(barTime) {
    const ui = root.ResearchUI;
    return `${ui?.currentContractId?.() || ''}|${ui?.currentTimeframe?.() || ''}|${barTime}`;
  }

  function saveTypedNoteToBar() {
    if (!state.activeBarKey) return;
    const inp = $('dynNoteInput');
    if (!inp) return;
    const prev = state.notesByBar[state.activeBarKey] || { tag: '', note: '', dirOverride: '' };
    state.notesByBar[state.activeBarKey] = { ...prev, note: inp.value };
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

  function estimatePillWidth(text) {
    let u = 0;
    for (const ch of String(text || '')) {
      u += ch.charCodeAt(0) > 255 ? 9.5 : 6.2;
    }
    return Math.max(26, Math.ceil(u + 10));
  }

  function collectOccupiedRects() {
    if (typeof document === 'undefined' || !document.querySelectorAll) return [];
    const rects = [];
    for (const sel of ['#savedSampleLayer .saved-annotation-label rect', '#annotationLayer .mr-hist-card rect']) {
      for (const el of document.querySelectorAll(sel)) {
        const x = Number(el.getAttribute?.('x'));
        const y = Number(el.getAttribute?.('y'));
        const w = Number(el.getAttribute?.('width'));
        const h = Number(el.getAttribute?.('height'));
        if (Number.isFinite(x) && Number.isFinite(y) && Number.isFinite(w) && Number.isFinite(h)) {
          rects.push([x, y, w, h]);
        }
      }
    }
    return rects;
  }

  function rectsOverlap(a, b, gap = 3) {
    return a[0] < b[0] + b[2] + gap && a[0] + a[2] + gap > b[0] && a[1] < b[1] + b[3] + gap && a[1] + a[3] + gap > b[1];
  }

  function cascadeRibbonColor(cas, waveDecayState = 'NONE') {
    if (cas === 'STATE_C_MA10_REVERSED' || cas === 'STATE_C_CASCADE_DECEL') return '#dc2626';
    if (waveDecayState === 'WAVE2_DECAY_20_35') return '#b91c1c';
    if (waveDecayState === 'WAVE2_DECAY_10_20') return '#ea580c';
    if (cas === 'STATE_B_SLOW_THEN_FAST') return '#d97706';
    if (cas === 'STATE_ARC_FAILED_SHIFT') return '#f59e0b';
    if (cas === 'STATE_ARC_BUILD') return '#8b5cf6';
    if (cas === 'STATE_A_FAST_SLOW_UP') return '#059669';
    if (waveDecayState === 'WAVE2_HANDOVER_5_10') return '#0d9488';
    return null;
  }

  function drawOverlay() {
    const svg = $('dynamicStateLayer');
    const ui = root.ResearchUI;
    const chart = ui?.mainChart?.();
    const candle = ui?.mainCandle?.();
    if (!svg || !chart || !candle || !isOverlayEnabled()) {
      if (svg) svg.innerHTML = '';
      if (!timelineWanted()) cancelTimeline();
      if (state.lastUnderlaySig !== 'off') {
        state.lastUnderlaySig = 'off';
        ui?.syncMAUnderlay?.();
      }
      renderBanner();
      return;
    }
    const tl = ensureTimeline();
    if (!tl || !tl.rows.length) {
      svg.innerHTML = pendingTimeline ? '<text x="12" y="20" fill="#738196" font-size="12">动态均线计算中…</text>' : '';
      if (state.lastUnderlaySig !== 'off') { state.lastUnderlaySig = 'off'; ui?.syncMAUnderlay?.(); }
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
    const casRibbonY = plotH - 10;
    const hideAfterLocked = Boolean(state.blindHideFuture && state.lockedTime != null);
    const lockTimeNum = state.lockedTime != null ? Number(state.lockedTime) : null;

    let out = `<defs><clipPath id="dynPlotClip" clipPathUnits="userSpaceOnUse"><rect x="0" y="0" width="${plotW}" height="${plotH}"></rect></clipPath></defs><g clip-path="url(#dynPlotClip)">`;

    // Target segment highlight band (only when focusRange is set, e.g. jumping from Dynamic Pools)
    if (state.focusRange && state.focusRange.startTime != null) {
      const fStart = Number(state.focusRange.startTime);
      let fEnd = Number(state.focusRange.endTime ?? fStart);
      if (hideAfterLocked && lockTimeNum != null) fEnd = Math.min(fEnd, lockTimeNum);
      if (!(hideAfterLocked && fStart > lockTimeNum)) {
        const nearestBar = target => {
          let lo = 0, hi = tl.bars.length;
          while (lo < hi) { const mid = (lo + hi) >>> 1; if (Number(tl.bars[mid].time) < target) lo = mid + 1; else hi = mid; }
          const right = Math.min(tl.bars.length - 1, lo), left = Math.max(0, right - 1);
          const bestIdx = Math.abs(Number(tl.bars[left].time) - target) <= Math.abs(Number(tl.bars[right].time) - target) ? left : right;
          return { bar: tl.bars[bestIdx], idx: bestIdx };
        };
        const bStart = nearestBar(fStart);
        const bEnd = nearestBar(fEnd);
        const cxS = bStart.bar ? ts.timeToCoordinate(bStart.bar.time) : null;
        const cxE = bEnd.bar ? ts.timeToCoordinate(bEnd.bar.time) : null;
        const sFinite = cxS != null && Number.isFinite(Number(cxS));
        const eFinite = cxE != null && Number.isFinite(Number(cxE));
        if (sFinite || eFinite) {
          let x1 = sFinite ? (Number(cxS) - halfBar) : (bStart.idx <= bEnd.idx ? 0 : plotW);
          let x2 = eFinite ? (Number(cxE) + halfBar) : (bEnd.idx >= bStart.idx ? plotW : 0);
          if (x1 > x2) { const tmp = x1; x1 = x2; x2 = tmp; }
          if (x2 >= 0 && x1 <= plotW) {
            const bx = Math.max(0, x1);
            const bw = Math.max(Math.max(4, barSpacing), Math.min(plotW, x2) - bx);
            if (bw > 0) {
              out += `<rect class="dyn-focus-band" x="${bx.toFixed(1)}" y="6" width="${bw.toFixed(1)}" height="${Math.max(12, plotH - 16).toFixed(1)}" fill="rgba(37, 99, 235, 0.09)" stroke="#2563eb" stroke-width="1" stroke-dasharray="4 3"></rect>`;
            }
          }
        }
      }
    }

    // Track 1 (stage/trend ribbon) & Track 2 (MA10xMA20 cascade risk ribbon)
    const [visibleStart, visibleEnd] = visibleIndexBounds(ts, tl.bars);
    for (let i = visibleStart; i < visibleEnd; i++) {
      const r = tl.rows[i];
      if (hideAfterLocked && Number(r.time) > lockTimeNum) continue;
      const cx = ts.timeToCoordinate(r.time);
      if (cx == null || !Number.isFinite(Number(cx))) continue;
      const x = Number(cx);
      if (x + halfBar < 0 || x - halfBar > plotW) continue;
      const stageKind = r.hasStage3 ? 'STAGE3' : (r.stage === 'Stage1_ImpulseExpand' ? 'STAGE1' : (r.stage === 'Stage2_CorridorPullback' ? 'STAGE2' : (r.stage === 'Stage4_ParallelOrbit' ? 'ORBIT' : (r.stage === 'Stage4_CruiseOrbit' ? 'CRUISE' : 'NEUTRAL'))));
      const stageMeta = KIND_META[stageKind] || KIND_META.NEUTRAL;
      const rw = Math.max(1.5, barSpacing).toFixed(1);
      const rx = (x - halfBar).toFixed(1);
      out += `<rect class="dyn-ribbon-stage" data-bar-time="${esc(r.time)}" x="${rx}" y="${ribbonY}" width="${rw}" height="4" fill="${stageMeta.color}" opacity="${stageKind === 'NEUTRAL' ? '0.42' : '0.92'}"></rect>`;
      const casCol = cascadeRibbonColor(r.cascadeState, r.waveDecayState);
      if (casCol) {
        out += `<rect class="dyn-ribbon-cascade" data-bar-time="${esc(r.time)}" x="${rx}" y="${casRibbonY}" width="${rw}" height="3" fill="${casCol}" opacity="0.92"></rect>`;
      }
    }

    // Two-lane priority-sorted deconflicted capsules
    const candPills = [];
    const pillStart = lowerBoundRowIndex(tl.inflections, visibleStart);
    const pillEnd = lowerBoundRowIndex(tl.inflections, visibleEnd);
    for (let pi = pillStart; pi < pillEnd; pi++) {
      const r = tl.inflections[pi];
      if (!r.badge) continue;
      if (hideAfterLocked && Number(r.time) > lockTimeNum) continue;
      const cx = ts.timeToCoordinate(r.time);
      if (cx == null || !Number.isFinite(Number(cx))) continue;
      const xCenter = Number(cx);
      if (xCenter < 10 || xCenter > plotW - 10) continue;
      const meta = KIND_META[r.kind] || KIND_META.NEUTRAL;
      const pillW = estimatePillWidth(r.badge);
      const px = Math.max(2, Math.min(plotW - pillW - 2, xCenter - pillW / 2));
      candPills.push({ row: r, meta, px, pillW, xCenter });
    }
    candPills.sort((a, b) => {
      const aLock = state.lockedTime != null && String(a.row.time) === String(state.lockedTime) ? 0 : 1;
      const bLock = state.lockedTime != null && String(b.row.time) === String(state.lockedTime) ? 0 : 1;
      return (aLock - bLock) || (a.row.pillPriority - b.row.pillPriority) || (a.row.index - b.row.index);
    });

    const taken = collectOccupiedRects();
    const laneYs = [plotH - 28, plotH - 46].filter(y => y >= 8);
    const placed = [];
    for (const c of candPills) {
      let chosenY = null;
      for (const ly of laneYs) {
        const box = [c.px, ly, c.pillW, 15];
        if (!taken.some(t => rectsOverlap(box, t, 3))) {
          taken.push(box);
          chosenY = ly;
          break;
        }
      }
      if (chosenY != null) placed.push({ ...c, py: chosenY });
    }
    placed.sort((a, b) => a.row.index - b.row.index);

    for (const p of placed) {
      const r = p.row;
      const meta = p.meta;
      const isActive = state.lockedTime != null && String(state.lockedTime) === String(r.time);
      const w2Tip = (r.waveDecayState && r.waveDecayState !== 'NONE') ? ` + ${WAVE_DECAY_LABELS[r.waveDecayState] || r.waveDecayState}` : '';
      const tip = `${r.fullBadge || r.badge} · ${r.stage}${r.cascadeState !== 'NEUTRAL' ? ' + ' + r.cascadeLabel : ''}${w2Tip} · 点击锁定`;
      if (state.lockedTime == null || isActive) {
        out += `<line class="dyn-pill-guide" x1="${p.xCenter.toFixed(1)}" x2="${p.xCenter.toFixed(1)}" y1="10" y2="${p.py.toFixed(1)}" stroke="#60a5fa" stroke-width="1" stroke-dasharray="3 3" opacity="${isActive ? '0.95' : '0.65'}"></line>`;
      }
      out += `<g class="dyn-pill${isActive ? ' active' : ''}" data-dyn-pill-time="${esc(r.time)}" data-dyn-kind="${esc(r.kind)}" data-dyn-stage3="${r.hasStage3 ? '1' : '0'}" data-dyn-cascade="${esc(r.cascadeState)}" tabindex="0" role="button" aria-label="${esc(tip)}"><title>${esc(tip)}</title><rect x="${p.px.toFixed(1)}" y="${p.py.toFixed(1)}" width="${p.pillW}" height="15" rx="3" fill="${meta.bg}" stroke="${meta.border}" stroke-width="${isActive ? '2.4' : '1'}"></rect><text x="${(p.px + p.pillW / 2).toFixed(1)}" y="${(p.py + 10.5).toFixed(1)}" text-anchor="middle" fill="${meta.text}">${esc(r.badge)}</text></g>`;
      if (isActive) {
        out += `<rect class="dyn-pill-ring" x="${(p.px - 2).toFixed(1)}" y="${(p.py - 2).toFixed(1)}" width="${(p.pillW + 4).toFixed(1)}" height="19" rx="4" fill="none" stroke="#2563eb" stroke-width="1.6" pointer-events="none"></rect>`;
      }
    }

    // Fallback forced capsule when locked from Pools on a bar with no native inflection badge (e.g. S1 / S2 / standalone)
    if (
      state.lockedTime != null &&
      state.focusRange != null &&
      !placed.some(p => String(p.row.time) === String(state.lockedTime)) &&
      laneYs.length > 0
    ) {
      const forcedRow = tl.byTime.get(String(state.lockedTime)) || activeBarRow(tl);
      if (forcedRow && !(hideAfterLocked && Number(forcedRow.time) > lockTimeNum)) {
        const cxF = ts.timeToCoordinate(forcedRow.time);
        if (cxF != null && Number.isFinite(Number(cxF))) {
          const xCenter = Number(cxF);
          if (xCenter >= 2 && xCenter <= plotW - 2) {
            const labelText = forcedRow.badge || state.focusRange.badgeText || (KIND_META[forcedRow.kind]?.label) || forcedRow.stage || '选中';
            const fMeta = state.focusRange.badgeStyle || KIND_META[forcedRow.kind] || KIND_META.NEUTRAL;
            const pillW = estimatePillWidth(labelText);
            const px = Math.max(2, Math.min(plotW - pillW - 2, xCenter - pillW / 2));
            const py = laneYs.find(ly => !taken.some(t => rectsOverlap([px, ly, pillW, 15], t, 3))) ?? laneYs[0];
            const tip = `${labelText} · ${forcedRow.stage || ''} · 已选中进入K线`;
            out += `<line class="dyn-pill-guide" x1="${xCenter.toFixed(1)}" x2="${xCenter.toFixed(1)}" y1="10" y2="${py.toFixed(1)}" stroke="#60a5fa" stroke-width="1" stroke-dasharray="3 3" opacity="0.95"></line>`;
            out += `<g class="dyn-pill active dyn-pill-forced" data-dyn-pill-time="${esc(forcedRow.time)}" data-dyn-kind="${esc(forcedRow.kind || 'NEUTRAL')}" data-dyn-stage3="${forcedRow.hasStage3 ? '1' : '0'}" data-dyn-cascade="${esc(forcedRow.cascadeState || 'NEUTRAL')}" tabindex="0" role="button" aria-label="${esc(tip)}"><title>${esc(tip)}</title><rect x="${px.toFixed(1)}" y="${py.toFixed(1)}" width="${pillW}" height="15" rx="3" fill="${esc(fMeta.bg)}" stroke="${esc(fMeta.border)}" stroke-width="2.4"></rect><text x="${(px + pillW / 2).toFixed(1)}" y="${(py + 10.5).toFixed(1)}" text-anchor="middle" fill="${esc(fMeta.text)}">${esc(labelText)}</text></g>`;
            out += `<rect class="dyn-pill-ring" x="${(px - 2).toFixed(1)}" y="${(py - 2).toFixed(1)}" width="${(pillW + 4).toFixed(1)}" height="19" rx="4" fill="none" stroke="#2563eb" stroke-width="1.6" pointer-events="none"></rect>`;
          }
        }
      }
    }

    // Active bar t marker + strictly slot-contained t+1 critical ticks (hidden during blind-hide lock)
    const act = activeBarRow(tl);
    if (act && act.side !== 0) {
      const cxT = ts.timeToCoordinate(act.time);
      if (cxT != null && Number.isFinite(Number(cxT))) {
        const xT = Number(cxT);
        out += `<line x1="${xT.toFixed(1)}" x2="${xT.toFixed(1)}" y1="${plotH - 12}" y2="${plotH}" stroke="#0f172a" stroke-width="1.5"></line>`;
        if (act.proj && !hideAfterLocked) {
          const nextBar = tl.bars[act.index + 1];
          const nextCx = nextBar ? ts.timeToCoordinate(nextBar.time) : null;
          const xNext = (nextCx != null && Number.isFinite(Number(nextCx))) ? Number(nextCx) : (xT + barSpacing);
          const tickHalf = Math.max(1.0, Math.min(5.5, barSpacing * 0.35));
          if (xNext >= 0 && xNext <= plotW) {
            const yKeep = candle.priceToCoordinate(act.proj.pKeep);
            if (yKeep != null && Number.isFinite(Number(yKeep))) {
              out += `<line class="dyn-tick-strict" x1="${(xNext - tickHalf).toFixed(1)}" x2="${(xNext + tickHalf).toFixed(1)}" y1="${Number(yKeep).toFixed(1)}" y2="${Number(yKeep).toFixed(1)}" stroke="#16a34a" stroke-width="2.2"><title>下一根严格保斜(SMA&EMA) ${act.proj.op} ${act.proj.pKeep.toFixed(2)}</title></line>`;
            }
            const yAbv = candle.priceToCoordinate(act.proj.pAboveSma);
            if (yAbv != null && Number.isFinite(Number(yAbv)) && Math.abs(act.proj.pAboveSma - act.proj.pKeep) > 1e-6) {
              out += `<line class="dyn-tick-above" x1="${(xNext - tickHalf).toFixed(1)}" x2="${(xNext + tickHalf).toFixed(1)}" y1="${Number(yAbv).toFixed(1)}" y2="${Number(yAbv).toFixed(1)}" stroke="#0284c7" stroke-width="1.8" stroke-dasharray="2 1"><title>下一根站稳SMA_f ${act.proj.op} ${act.proj.pAboveSma.toFixed(2)}</title></line>`;
            }
            const yExp = candle.priceToCoordinate(act.proj.pExpand);
            if (yExp != null && Number.isFinite(Number(yExp))) {
              out += `<line class="dyn-tick-expand" x1="${(xNext - tickHalf).toFixed(1)}" x2="${(xNext + tickHalf).toFixed(1)}" y1="${Number(yExp).toFixed(1)}" y2="${Number(yExp).toFixed(1)}" stroke="#ea580c" stroke-width="2" stroke-dasharray="3 2"><title>下一根保扩口(f,s) ${act.proj.op} ${act.proj.pExpand.toFixed(2)}</title></line>`;
            }
          }
        }
      }
    }

    svg.innerHTML = out + '</g>';
    const hlSig = act ? ((act.highlightPeriods && act.highlightPeriods.length ? act.highlightPeriods : act.triad).join(',')) : '';
    const nextSig = isOverlayEnabled() && act && act.side !== 0 ? `${act.time}:${hlSig}` : 'off';
    if (nextSig !== state.lastUnderlaySig) {
      state.lastUnderlaySig = nextSig;
      ui?.syncMAUnderlay?.();
    }
    renderBanner();
  }

  function underlaySegments() {
    if (!isOverlayEnabled()) return [];
    const tl = ensureTimeline();
    const act = activeBarRow(tl);
    if (!tl || !act || act.side === 0) return [];
    const periods = (Array.isArray(act.highlightPeriods) && act.highlightPeriods.length) ? act.highlightPeriods : act.triad;
    const maxS = periods.length ? Math.max(...periods) : act.triad[2];
    const startIdx = Math.max(0, act.index - Math.max(30, maxS));
    const startTime = tl.bars[startIdx]?.time;
    const endTime = act.time;
    const out = [];
    for (const period of periods) {
      const series = tl.smas[period];
      if (!series) continue;
      const pts = [];
      for (let k = startIdx; k <= act.index; k++) {
        const val = series[k];
        if (!Number.isFinite(val)) continue;
        pts.push({
          time: tl.bars[k].time,
          value: val,
          gap_before: isGap(tl.bars[k]),
        });
      }
      if (pts.length) {
        out.push({
          id: `dyn-triad-${period}`,
          period,
          start_time: startTime,
          end_time: endTime,
          display_points: pts,
        });
      }
    }
    return out;
  }

  function plainSummary(act) {
    if (!act || act.side === 0) return '均线纠缠或暂缺清晰载体';
    const hlTriad = (act.highlightTriad && act.highlightTriad !== 'NONE') ? act.highlightTriad : act.triad.join('-');
    const periods = (Array.isArray(act.highlightPeriods) && act.highlightPeriods.length) ? act.highlightPeriods : act.triad;
    const isStandalone = Boolean(act.isStandalonePair);
    const lineType = isStandalone ? '双线' : (periods.length > 3 ? `${periods.length}线重叠` : '三线');
    const overlapSuffix = !isStandalone && periods.length > 3 && Array.isArray(act.overlapTriads) && act.overlapTriads.length >= 2
      ? `（${periods.length}线 ${hlTriad} · ${act.overlapTriads.join(' + ')} 重叠提权）`
      : '';
    const wideSuffix = act.wideCorridor && act.wideCorridor.isWide
      ? ` · 宽距走廊 MA${act.wideCorridor.pair} ${act.wideCorridor.widthAtr.toFixed(2)}ATR${act.wideCorridor.expanding ? ' 扩' : ''}`
      : '';
    const macroWarnSuffix = act.opposingMacroMa ? ` · ⚠️逆MA${act.opposingMacroMa}背景` : '';
    const w2 = act.waveDecayState || 'NONE';
    if (w2 === 'WAVE2_DECAY_20_35') return `20×35大周期二段衰减背离，高危离场信号（停新仓、防主波翻转）${wideSuffix}${macroWarnSuffix}`;
    if (w2 === 'WAVE2_DECAY_10_20') return `10×20二段衰减背离：二段推进力度衰减且回撤吞半，谨防假延续与中线撤离${wideSuffix}${macroWarnSuffix}`;
    if (act.cascadeState === 'STATE_C_MA10_REVERSED') return `MA10已逆向拐头，谨防趋势转弱（空仓观望）${wideSuffix}${macroWarnSuffix}`;
    if (act.cascadeState === 'STATE_C_CASCADE_DECEL') return `MA5→10→20三级减速且10-20缩口，高危快退${wideSuffix}${macroWarnSuffix}`;
    if (act.isParallelOrbit) {
      const ovTxt = act.overlapCount >= 2 && Array.isArray(act.overlapTriads) ? `（${act.overlapTriads.join(' + ')} · ${act.overlapCount}重轨道提权）` : '';
      if (act.hasStage3) return `平行轨道顺势回踩重启（${hlTriad}轨道托底 + S3合流）${ovTxt}${wideSuffix}${macroWarnSuffix}`;
      return `平行轨道 ${hlTriad} 同向平行推进，轨距平稳且MA10守轨（顺轨持仓/回踩关注S3）${ovTxt}${wideSuffix}${macroWarnSuffix}`;
    }
    if (act.hasStage3) return `回踩走廊后同向重启（${hlTriad}${isStandalone ? '双线共振' : (periods.length > 3 ? `${periods.length}线重叠共振` : '三线共振')}）${overlapSuffix}${wideSuffix}${macroWarnSuffix}`;
    if (w2 === 'WAVE2_HANDOVER_5_10') return `5×10二段衰减移交：快级动能衰退（5-10-20已停S3），转观察10-20级别支撑${wideSuffix}${macroWarnSuffix}`;
    if (act.cascadeState === 'STATE_ARC_FAILED_SHIFT') return `MA35减速致10-20-35成弧失败，转观察35-60是否成弧（或等MA35再向趋势加速后回看20-35）${wideSuffix}${macroWarnSuffix}`;
    if (act.cascadeState === 'STATE_ARC_BUILD') {
      const base = act.stage === 'Stage1_ImpulseExpand'
        ? '三线顺势S1拉开，且MA10已穿MA20正拉动MA20拐头成弧（关注10-20-35蓄势）'
        : 'MA10已穿MA20，正拉动MA20拐头成弧（关注10-20-35蓄势）';
      return `${base}${wideSuffix}${macroWarnSuffix}`;
    }
    if (act.cascadeState === 'STATE_B_SLOW_THEN_FAST') return `MA20减速后快线急冲，慎追防最后一波${wideSuffix}${macroWarnSuffix}`;
    if (act.cascadeState === 'STATE_A_FAST_SLOW_UP') return `快线微缓但MA20与慢线仍稳步推进（良性）${overlapSuffix}${wideSuffix}${macroWarnSuffix}`;
    if (act.stage === 'Stage2_CorridorPullback') return `价格回踩${hlTriad}${isStandalone ? '双线' : ''}走廊蓄势${overlapSuffix}${wideSuffix}${macroWarnSuffix}`;
    if (act.stage === 'Stage1_ImpulseExpand') return `${hlTriad}${lineType}顺势拉开${overlapSuffix}${wideSuffix}${macroWarnSuffix}`;
    if (act.stage === 'Stage4_CruiseOrbit') return `${lineType} ${hlTriad} 顺势过渡巡航，间距调整中${overlapSuffix}${wideSuffix}${macroWarnSuffix}`;
    return `均线纠缠或暂缺清晰载体${wideSuffix}`;
  }

  function currentSymbolLabel() {
    const ui = root.ResearchUI;
    const c = ui?.evolutionEventState?.()?.contract;
    const raw = String(c?.name || c?.symbol || ui?.currentContractId?.() || '').trim();
    if (!raw) return '';
    return raw
      .replace(/加权指数$/, '')
      .replace(/^(?:tianqin|mt4):/i, '')
      .replace(/^KQ\.i@/i, '');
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

    const nextKey = barNoteKey(act.time);
    if (state.activeBarKey && state.activeBarKey !== nextKey) {
      saveTypedNoteToBar();
    }
    state.activeBarKey = nextKey;
    const barRec = state.notesByBar[nextKey] || { tag: '', note: '', dirOverride: '' };

    const meta = KIND_META[act.kind] || KIND_META.NEUTRAL;
    const timeStr = root.ResearchUI?.timeLabel?.(act.time) || String(act.time);
    const dirTxt = act.side > 0 ? '🟢多' : (act.side < 0 ? '🔴空' : '⚪平');
    const symTxt = currentSymbolLabel();
    const tfTxt = String(root.ResearchUI?.currentTimeframe?.() || '').trim();
    const headParts = [symTxt, tfTxt].filter(Boolean).join(' ');
    const headSuffix = headParts ? ` ${headParts}` : '';
    const sl = act.slopes;
    const slopeTxt = sl
      ? `d3:${sl.d3 >= 0 ? '+' : ''}${sl.d3.toFixed(1)} | d5:${sl.d5 >= 0 ? '+' : ''}${sl.d5.toFixed(1)} | d10:${sl.d10 >= 0 ? '+' : ''}${sl.d10.toFixed(1)} | d2e20:${sl.d2_ema20 >= 0 ? '+' : ''}${sl.d2_ema20.toFixed(1)}`
      : '—';

    const lockBtnTxt = state.lockedTime != null ? '✕ 解锁跟随' : '📌 锁定此K';
    const badgeLabel = act.fullBadge || act.badge || meta.label;
    const summaryTxt = plainSummary(act);
    const periods = (Array.isArray(act.highlightPeriods) && act.highlightPeriods.length) ? act.highlightPeriods : act.triad;
    const hlTriad = (act.highlightTriad && act.highlightTriad !== 'NONE') ? act.highlightTriad : act.triad.join('-');
    const linePrefix = act.isParallelOrbit
      ? (act.overlapCount >= 2 ? `${act.overlapCount}重轨道` : '双线轨道')
      : (act.isStandalonePair ? '双线' : (periods.length > 3 ? `${periods.length}线共振` : '三线'));
    const w2Txt = (act.waveDecayState && act.waveDecayState !== 'NONE') ? ` · ${WAVE_DECAY_LABELS[act.waveDecayState] || act.waveDecayState}` : '';
    const macroTxt = act.opposingMacroMa ? ` · 逆MA${act.opposingMacroMa}` : '';
    const techTip = `${linePrefix} ${hlTriad} · 连续 N*=${act.nStar} · 慢损 ${act.maxBrokenCarrierDepth} · ${slopeTxt}${w2Txt}${macroTxt}`;
    const tagBtn = t => `<button type="button" class="mr-banner-rate${barRec.tag === t.id ? ' sel good' : ''}" data-dyn-tag="${t.id}">${t.text}</button>`;
    const dirPickHtml = act.side === 0
      ? `<span class="dyn-dir-pick"><button type="button" class="quiet-btn${barRec.dirOverride === 'long' ? ' active' : ''}" data-dyn-dir="long">多</button><button type="button" class="quiet-btn${barRec.dirOverride === 'short' ? ' active' : ''}" data-dyn-dir="short">空</button></span>`
      : '';

    el.hidden = false;
    el.innerHTML = `
      <div class="mr-banner-row mr-banner-top">
        <div class="mr-banner-info dyn-banner-copy" role="button" tabindex="0" title="点击复制完整动态状态信息" aria-label="复制完整动态状态信息">
          <span class="dyn-badge" style="background:${meta.bg};color:${meta.text};border-color:${meta.border}">${esc(badgeLabel)}</span>
          <strong>${dirTxt}${esc(headSuffix)} ${esc(timeStr)}</strong>
          <span class="mr-banner-meta" title="${esc(techTip)}">${linePrefix} <code>${esc(hlTriad)}</code> · ${esc(summaryTxt)}</span>
        </div>
        <div class="mr-banner-nav">
          <label class="mr-blind-toggle"><input type="checkbox" id="dynBlindHideToggle" ${state.blindHideFuture ? 'checked' : ''}> 🙈 盲判隐后</label>
          <button type="button" class="quiet-btn" id="dynLockToggleBtn">${lockBtnTxt}</button>
        </div>
      </div>
      <div class="mr-banner-row mr-banner-edit">
        <div class="mr-banner-rates">
          ${OBS_TAGS.map(tagBtn).join('')}
          ${dirPickHtml}
        </div>
        <input id="dynNoteInput" class="mr-banner-note" type="text" value="${esc(barRec.note || '')}" placeholder="记录本柱动态观察（随K线独立暂存，不串档，不改右侧编辑表单）">
        <button type="button" class="primary-btn mr-banner-save" id="dynSaveSampleBtn" ${state.saveInFlight ? 'disabled' : ''}>💾 存入观察</button>
      </div>
    `;
    const renderedInp = $('dynNoteInput');
    if (renderedInp) renderedInp.value = barRec.note || '';
  }

  function buildQuickSamplePayload({ act, contractId, timeframe, datasetId, maConfig, noteRec }) {
    const dir = act.side > 0 ? 'long' : (act.side < 0 ? 'short' : (noteRec?.dirOverride || ''));
    if (dir !== 'long' && dir !== 'short') {
      return { ok: false, reason: 'missing_direction', message: '当前无单边载体方向，请先点击 多/空 指定方向后再存入观察' };
    }
    const tagObj = OBS_TAGS.find(t => t.id === noteRec?.tag);
    const noteBody = String(noteRec?.note || '').trim();
    const ver = act.version || state.matrixVersion || 'v4';
    const groups = [
      `dynamic-state-${ver}`,
      `triad-${act.triad.join('-')}`,
      `cascade-${act.cascadeState}`,
      ...(act.waveDecayState && act.waveDecayState !== 'NONE' ? [`wave-${act.waveDecayState}`] : []),
      ...(tagObj ? [`obs-${tagObj.meta}`] : []),
    ];
    const autoSummary = `[${act.badge || act.stage}] ${act.triad.join('-')} N*=${act.nStar} broken=${act.maxBrokenCarrierDepth}${tagObj ? ' | ' + tagObj.text : ''}`;
    return {
      ok: true,
      payload: {
        schema_version: 2,
        contract_id: contractId,
        timeframe,
        dataset_id: datasetId,
        direction: dir,
        category: 'pending',
        outcome: 'pending',
        main_judgment_time: act.time,
        observation_time: act.time,
        context: null,
        context_note: '',
        entry_ma: null,
        entry_candles: null,
        entry_stop_loss: null,
        exit_ma: null,
        exit_candles: null,
        exit_time: null,
        entry_time: null,
        entry_price_mode: 'close',
        exit_price_mode: 'close',
        add_position_points: [],
        add_position_stop_losses: [],
        ma_segments: [],
        process_stages: [],
        note: noteBody ? `${noteBody} || ${autoSummary}` : autoSummary,
        ma_config: maConfig,
        entry_region: null,
        research_meta: {
          family: 'MA10x20-动态走势观察',
          groups,
          main_ma: [act.triad[0], act.triad[1]],
          aux_ma: act.triad.length > 2 ? [act.triad[2]] : [],
          event_id: '',
          hypotheses: `${ver} stage=${act.stage} cascade=${act.cascadeState} wave=${act.waveDecayState || 'NONE'} N*=${act.nStar} broken=${act.maxBrokenCarrierDepth} tag=${tagObj?.id || 'none'}`,
        },
      },
    };
  }

  async function saveQuickSample() {
    if (state.saveInFlight) return false;
    saveTypedNoteToBar();
    const ui = root.ResearchUI;
    const tl = ensureTimeline();
    const act = activeBarRow(tl);
    if (!ui || !act) return false;

    const evState = ui.evolutionEventState?.();
    const contractId = evState?.contract?.id || ui.currentContractId?.();
    const timeframe = evState?.timeframe || ui.currentTimeframe?.();
    const datasetId = evState?.datasetId;
    if (!contractId || !timeframe || !datasetId) {
      toast('缺少当前行情 dataset_id，无法独立存入');
      return false;
    }

    const key = barNoteKey(act.time);
    const noteRec = state.notesByBar[key] || { tag: '', note: '', dirOverride: '' };
    const maConfig = Array.isArray(ui.MAS) ? ui.MAS : [];
    const built = buildQuickSamplePayload({ act, contractId, timeframe, datasetId, maConfig, noteRec });
    if (!built.ok) {
      toast(built.message);
      return false;
    }

    state.saveInFlight = true;
    renderBanner();
    try {
      const res = await fetch('/api/strategies/STR-V2-0012/samples', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(built.payload),
      });
      let body = null;
      try { body = await res.json(); } catch (_) {}
      if (!res.ok) {
        const msg = body?.error || body?.message || `HTTP ${res.status}`;
        throw new Error(msg);
      }
      delete state.notesByBar[key];
      const inp = $('dynNoteInput');
      if (inp) inp.value = '';
      void ui.refreshSavedAnnotations?.(true);
      toast(`已独立存入 STR-V2-0012 (${body?.sample?.id || 'OK'}) · outcome=pending · 右侧编辑未受影响`);
      return body;
    } catch (err) {
      toast(`独立存入失败：${err.message}`);
      return false;
    } finally {
      state.saveInFlight = false;
      renderBanner();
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

  function formatCellHtml(sym, tf, c) {
    if (!c || c.status !== 'OK') return '<td>—</td>';
    const st = String(c.stage || '');
    const cas = String(c.cascade_state || 'NEUTRAL');
    const w2 = String(c.wave_decay_state || 'NONE');
    const hasS3 = Boolean(c.has_stage3 || st.includes('Stage3'));
    const isOrb = st === 'Stage4_ParallelOrbit' || Boolean(c.is_parallel_orbit);
    const oc = Number(c.overlap_count || 0);
    const dirCh = c.side === 'LONG' ? '多' : (c.side === 'SHORT' ? '空' : '平');
    let cls = 'neu', txt = dirCh;
    if (w2 === 'WAVE2_DECAY_20_35') { cls = 'w2d'; txt = `${dirCh}🛑20×35`; }
    else if (w2 === 'WAVE2_DECAY_10_20') { cls = 'w2d'; txt = `${dirCh}🟠10×20`; }
    else if (hasS3 && isOrb && !cas.startsWith('STATE_C') && cas !== 'STATE_B_SLOW_THEN_FAST') { cls = 'orb'; txt = `${dirCh}🟦${oc >= 2 ? oc : ''}★`; }
    else if (hasS3 && cas === 'STATE_B_SLOW_THEN_FAST') { cls = 's3b'; txt = `${dirCh}★B`; }
    else if (hasS3) { cls = 's3'; txt = `${dirCh}★`; }
    else if (cas.startsWith('STATE_C')) { cls = 'dec'; txt = cas === 'STATE_C_MA10_REVERSED' ? `${dirCh}10逆` : `${dirCh}C`; }
    else if (isOrb) { cls = 'orb'; txt = `${dirCh}🟦轨${oc >= 2 ? oc : ''}`; }
    else if (cas === 'STATE_B_SLOW_THEN_FAST') { cls = 's3b'; txt = `${dirCh}🟠B`; }
    else if (w2 === 'WAVE2_HANDOVER_5_10') { cls = 'orb'; txt = `${dirCh}🔄5×10`; }
    else if (cas === 'STATE_A_FAST_SLOW_UP') { cls = 's1'; txt = `${dirCh}🟢A`; }
    else if (st.includes('Decay')) { cls = 'dec'; txt = `${dirCh}⚠`; }
    else if (st.includes('Stage2')) { cls = 's2'; txt = `${dirCh}S2`; }
    else if (st.includes('Stage1')) { cls = 's1'; txt = `${dirCh}S1`; }
    else if (st.includes('Orbit')) { cls = 'orb'; txt = `${dirCh}🔹渡`; }
    const title = `${sym} ${tf} | ${c.last_time || ''} | ${st} | ${cas}${w2 !== 'NONE' ? ' | ' + w2 : ''} | N*=${c.continuous_active_depth_N_star ?? '-'} brk=${c.max_broken_carrier_depth ?? '-'}`;
    return `<td><button type="button" class="dyn-cell ${cls}" data-dyn-sym="${esc(sym)}" data-dyn-tf="${esc(tf)}" title="${esc(title)}">${esc(txt)}</button></td>`;
  }

  function renderMatrixPanel() {
    const el = $('dynamicMatrixPanel');
    if (!el || !state.panelOpen) return;

    const tl = ensureTimeline();
    const curRows = (tl?.inflections || []).slice().reverse().filter(r => {
      if (state.filter === 'ALL') return true;
      if (state.filter === 'STAGE3') return r.hasStage3;
      if (state.filter === 'ORBIT') return r.stage === 'Stage4_ParallelOrbit' || r.isParallelOrbit;
      if (state.filter === 'WAVE2_DECAY') return (r.waveDecayState && r.waveDecayState !== 'NONE') || r.kind === 'MACRO_DECAY';
      if (state.filter === 'STATE_B') return r.cascadeState === 'STATE_B_SLOW_THEN_FAST';
      if (state.filter === 'STATE_C') return r.cascadeState.startsWith('STATE_C');
      return r.kind === state.filter;
    });

    const filterBtn = (k, txt) => `<button type="button" class="quiet-btn${state.filter === k ? ' active' : ''}" data-dyn-filter="${k}">${txt}</button>`;

    const curListHtml = curRows.length
      ? curRows.slice(0, 60).map(r => {
          const meta = KIND_META[r.kind] || KIND_META.NEUTRAL;
          const tStr = root.ResearchUI?.timeLabel?.(r.time) || String(r.time);
          const dir = r.side > 0 ? '多' : (r.side < 0 ? '空' : '平');
          return `<button type="button" class="dyn-inflection-row" data-dyn-jump="${esc(r.time)}">
            <span class="dyn-dot" style="background:${meta.color}"></span>
            <span class="dyn-row-time">${esc(tStr)}</span>
            <span class="dyn-row-tag">${esc(r.badge || meta.label)}</span>
            <span class="dyn-row-meta">${dir} ${r.triad.join('-')}</span>
          </button>`;
        }).join('')
      : '<div class="empty-copy">当前图未检出匹配该筛选的状态拐点。</div>';

    let matrixHtml = '';
    if (state.matrixLoading) {
      matrixHtml = `<div class="empty-copy">正在加载 ${esc(state.matrixVersion)} 全市场 15×9 矩阵…</div>`;
    } else if (state.matrixError) {
      matrixHtml = `<div class="empty-copy">${esc(state.matrixError)}</div>`;
    } else if (state.matrixData?.matrix) {
      const syms = state.matrixData.symbols || [];
      const routes = state.matrixData.routes || {};
      const verTag = state.matrixData.version || state.matrixVersion;
      const genAt = state.matrixData.generated_at || '';
      matrixHtml = `<div class="empty-copy">版本 <code>${esc(verTag)}</code> · 生成 <code>${esc(genAt)}</code></div>` +
        `<div class="dyn-grid-wrap"><table class="dyn-grid-table"><thead><tr><th>品种</th>${MATRIX_TFS.map(tf => `<th>${tf}</th>`).join('')}<th>路由权限</th></tr></thead><tbody>` +
        syms.map(sym => {
          const shortSym = sym.replace(/^KQ\.i@/, '').split('.').pop();
          const row = state.matrixData.matrix[sym] || {};
          const rt = routes[sym] || {};
          const cells = MATRIX_TFS.map(tf => formatCellHtml(sym, tf, row[tf])).join('');
          const permShort = String(rt.permission || '—').split(' ')[0];
          const permTip = `${rt.as_of || ''} · ${rt.action_summary || ''}`;
          return `<tr><th>${esc(shortSym)}</th>${cells}<td class="dyn-route-cell" title="${esc(permTip)}"><code>${esc(permShort)}</code></td></tr>`;
        }).join('') + '</tbody></table></div>';
    } else {
      matrixHtml = '<div class="empty-copy">点击右上角 ↻ 加载全市场 15×9 矩阵。</div>';
    }

    const isFrozen = ['v1', 'v2', 'v3'].includes(state.matrixVersion);
    el.innerHTML = `
      <div class="panel-head contracts-view-head sidebar-nav-head"><nav class="contracts-view-switch" aria-label="左侧面板">
        <button type="button" id="dynBackToContractsBtn">合约</button>
        <button type="button" class="active" aria-current="page">矩阵</button>
        <button type="button" id="dynToSignalsBtn">信号</button>
      </nav></div>
      <div class="sidebar-secondary-actions">
        <select id="dynMatrixVersion" aria-label="矩阵版本">
          <option value="v4"${state.matrixVersion === 'v4' ? ' selected' : ''}>v4 (现行)</option>
          <option value="v3"${state.matrixVersion === 'v3' ? ' selected' : ''}>v3 (冻结)</option>
          <option value="v2"${state.matrixVersion === 'v2' ? ' selected' : ''}>v2 (冻结)</option>
          <option value="v1"${state.matrixVersion === 'v1' ? ' selected' : ''}>v1 (冻结)</option>
        </select>
        <button type="button" class="quiet-btn" id="dynRefreshMatrixBtn" ${isFrozen ? 'disabled title="冻结版本只读"' : ''}>↻</button>
      </div>
      <div class="dyn-filters">
        ${filterBtn('ALL', '全部')}
        ${filterBtn('STAGE3', '🚀 S3合流')}
        ${filterBtn('ORBIT', '🟦 平行轨道')}
        ${filterBtn('WAVE2_DECAY', '🟠 二段背离')}
        ${filterBtn('STATE_B', '🟡 慢缓快冲')}
        ${filterBtn('STATE_C', '🔴 空头/逆向')}
      </div>
      <div class="dyn-section-title">当前图拐点巡检（${curRows.length} 处 · 点击跳看）</div>
      <div class="dyn-inflection-list">${curListHtml}</div>
      <div class="dyn-section-title">全市场 15×9 矩阵（含 2d 与路由时效）</div>
      ${matrixHtml}
    `;
  }

  async function fetchMatrix(force = false) {
    if (state.matrixLoading) return;
    if (force && ['v1', 'v2', 'v3'].includes(state.matrixVersion)) {
      toast(`${state.matrixVersion} 为只读冻结快照，禁止覆盖重算`);
      return;
    }
    state.matrixLoading = true;
    state.matrixError = '';
    renderMatrixPanel();
    try {
      const qs = `?version=${encodeURIComponent(state.matrixVersion)}${force ? '&refresh=1' : ''}`;
      const r = await fetch(`/api/dynamic-state/matrix${qs}`);
      if (!r.ok) {
        let msg = `HTTP ${r.status}`;
        try { const b = await r.json(); if (b?.error) msg = b.error; } catch (_) {}
        throw new Error(r.status === 404 ? `未找到 ${state.matrixVersion} 矩阵快照 (404)` : msg);
      }
      state.matrixData = await r.json();
    } catch (err) {
      state.matrixError = err.message;
    } finally {
      state.matrixLoading = false;
      renderMatrixPanel();
    }
  }

  async function setPanelOpen(open) {
    if (open && root.ModelReviewUI?.state?.on) {
      if (!(await root.ModelReviewUI.exit())) return false;
    }
    state.panelOpen = Boolean(open);
    if (!timelineWanted()) cancelTimeline();
    $('workspaceLayout')?.classList?.toggle('dynamic-matrix-mode', state.panelOpen);
    const panel = $('dynamicMatrixPanel');
    if (panel) panel.hidden = !state.panelOpen;
    if (state.panelOpen) {
      renderMatrixPanel();
      if (!state.matrixData && !state.matrixError) void fetchMatrix(false);
    }
    return true;
  }

  function setBlindHideFuture(val) {
    state.blindHideFuture = Boolean(val);
    drawOverlay();
  }

  function setLockedTime(t) {
    saveTypedNoteToBar();
    state.lockedTime = t == null ? null : Number(t);
    if (state.lockedTime == null) state.focusRange = null;
    drawOverlay();
  }

  function setFocusRange(startTime, endTime, meta = null) {
    if (startTime == null) {
      state.focusRange = null;
    } else {
      const st = Number(startTime);
      const et = endTime == null ? st : Number(endTime);
      state.focusRange = {
        startTime: Number.isFinite(st) ? st : startTime,
        endTime: Number.isFinite(et) ? et : st,
        badgeText: meta?.badgeText ? String(meta.badgeText) : '',
        badgeStyle: meta?.badgeStyle && typeof meta.badgeStyle === 'object' ? { ...meta.badgeStyle } : null,
      };
    }
    drawOverlay();
  }

  function resolveFocusPillTime(startTime, endTime) {
    const tl = ensureTimeline();
    if (!tl) {
      if (pendingTimeline && startTime != null) deferredFocus = { start: startTime, end: endTime == null ? startTime : endTime };
      return startTime;
    }
    if (!tl.inflections.length || startTime == null) return startTime;
    const sNum = Number(startTime);
    const eNum = endTime == null ? sNum : Number(endTime);
    const exact = tl.inflections.find(r => r.badge && String(r.time) === String(startTime));
    if (exact) return exact.time;
    if (Number.isFinite(sNum) && Number.isFinite(eNum)) {
      const lo = Math.min(sNum, eNum);
      const hi = Math.max(sNum, eNum);
      const inSpan = tl.inflections.find(r => r.badge && Number(r.time) >= lo && Number(r.time) <= hi);
      if (inSpan) return inSpan.time;
    }
    return startTime;
  }

  function bindEvents() {
    $('switchToMatrixBtn')?.addEventListener('click', () => setPanelOpen(true));
    $('showDynamicStateOnChart')?.addEventListener('change', () => drawOverlay());

    $('dynamicStateLayer')?.addEventListener('click', e => {
      const pill = e.target?.closest?.('[data-dyn-pill-time]');
      if (!pill) return;
      e.preventDefault?.();
      e.stopPropagation?.();
      saveTypedNoteToBar();
      const t = pill.dataset.dynPillTime;
      state.lockedTime = (state.lockedTime != null && String(state.lockedTime) === String(t)) ? null : Number(t);
      if (state.lockedTime == null) state.focusRange = null;
      drawOverlay();
    });

    $('dynamicStateBanner')?.addEventListener('input', e => {
      if (e.target?.id === 'dynNoteInput') saveTypedNoteToBar();
    });

    $('dynamicStateBanner')?.addEventListener('change', e => {
      if (e.target?.id === 'dynBlindHideToggle') {
        state.blindHideFuture = Boolean(e.target.checked);
        drawOverlay();
      }
    });

    const copyBannerInfo = async info => {
      const text = info.textContent.replace(/\s+/g, ' ').trim();
      let copied = false;
      try { await root.navigator.clipboard.writeText(text); copied = true; }
      catch (_) {
        const input = document.createElement('textarea');
        const focus = document.activeElement;
        input.value = text;
        input.setAttribute('readonly', '');
        input.style.cssText = 'position:fixed;opacity:0;pointer-events:none';
        document.body.appendChild(input);
        try { input.select(); copied = Boolean(document.execCommand?.('copy')); }
        catch (_) { copied = false; }
        finally { input.remove(); focus?.focus?.({ preventScroll: true }); }
      }
      toast(copied ? '已复制动态状态信息' : '复制失败，请手动选择文字复制');
    };
    $('dynamicStateBanner')?.addEventListener('keydown', e => {
      const info = e.target?.closest?.('.dyn-banner-copy');
      if (info && (e.key === 'Enter' || e.key === ' ')) {
        e.preventDefault(); e.stopPropagation(); void copyBannerInfo(info);
      }
    });
    $('dynamicStateBanner')?.addEventListener('click', e => {
      const info = e.target?.closest?.('.dyn-banner-copy');
      if (info) { void copyBannerInfo(info); return; }
      if (e.target?.id === 'dynLockToggleBtn') {
        saveTypedNoteToBar();
        if (state.lockedTime != null) {
          state.lockedTime = null;
          state.focusRange = null;
        } else {
          const tl = ensureTimeline();
          const act = activeBarRow(tl);
          if (act) state.lockedTime = act.time;
        }
        drawOverlay();
        return;
      }
      const tb = e.target?.closest?.('[data-dyn-tag]');
      if (tb) {
        saveTypedNoteToBar();
        const tl = ensureTimeline();
        const act = activeBarRow(tl);
        if (act) {
          const key = barNoteKey(act.time);
          const cur = state.notesByBar[key] || { tag: '', note: '', dirOverride: '' };
          cur.tag = cur.tag === tb.dataset.dynTag ? '' : tb.dataset.dynTag;
          state.notesByBar[key] = cur;
          renderBanner();
        }
        return;
      }
      const db = e.target?.closest?.('[data-dyn-dir]');
      if (db) {
        saveTypedNoteToBar();
        const tl = ensureTimeline();
        const act = activeBarRow(tl);
        if (act) {
          const key = barNoteKey(act.time);
          const cur = state.notesByBar[key] || { tag: '', note: '', dirOverride: '' };
          cur.dirOverride = db.dataset.dynDir;
          state.notesByBar[key] = cur;
          renderBanner();
        }
        return;
      }
      if (e.target?.id === 'dynSaveSampleBtn') {
        void saveQuickSample();
      }
    });

    $('dynamicMatrixPanel')?.addEventListener('change', e => {
      if (e.target?.id === 'dynMatrixVersion') {
        state.matrixVersion = e.target.value || 'v4';
        state.matrixData = null;
        state.cachedKey = '';
        state.cachedTimeline = null;
        drawOverlay();
        void fetchMatrix(false);
      }
    });

    $('dynamicMatrixPanel')?.addEventListener('click', async e => {
      if (e.target?.id === 'dynBackToContractsBtn') { void setPanelOpen(false); return; }
      if (e.target?.id === 'dynToSignalsBtn') { void root.ModelReviewUI?.enter?.(null, { queueOnly: true }); return; }
      if (e.target?.id === 'dynRefreshMatrixBtn') { void fetchMatrix(true); return; }
      const fb = e.target?.closest?.('[data-dyn-filter]');
      if (fb) { state.filter = fb.dataset.dynFilter; renderMatrixPanel(); return; }
      const jb = e.target?.closest?.('[data-dyn-jump]');
      if (jb) {
        saveTypedNoteToBar();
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

    document.addEventListener('keydown', e => {
      if (e.key === 'Escape' && state.lockedTime != null) {
        saveTypedNoteToBar();
        state.lockedTime = null;
        state.focusRange = null;
        drawOverlay();
      }
    });
  }

  function onCrosshair(time) {
    const nextHover = time != null ? time : null;
    if (state.lockedTime == null && String(nextHover ?? '') !== String(state.hoverTime ?? '')) {
      saveTypedNoteToBar();
    }
    state.hoverTime = nextHover;
    if (state.lockedTime == null) drawOverlay();
  }

  function onBarsChanged() {
    saveTypedNoteToBar();
    cancelTimeline();
    deferredFocus = null;
    state.cachedKey = '';
    state.cachedTimeline = null;
    cachedBars = null;
    state.lockedTime = null;
    state.focusRange = null;
    state.hoverTime = null;
    state.activeBarKey = '';
    state.lastUnderlaySig = '';
    if (state.panelOpen) renderMatrixPanel();
    drawOverlay();
  }

  if (typeof document !== 'undefined') {
    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', bindEvents);
    else bindEvents();
  }

  const apiObj = {
    analyzeSeriesTimeline,
    analyzeSeriesTimelineV4Chunked,
    visibleIndexBounds,
    buildQuickSamplePayload,
    saveQuickSample,
    drawOverlay,
    underlaySegments,
    onCrosshair,
    onBarsChanged,
    setPanelOpen,
    setBlindHideFuture,
    setLockedTime,
    setFocusRange,
    resolveFocusPillTime,
    renderBanner,
    renderMatrixPanel,
    KIND_META,
    OBS_TAGS,
    getState: () => state,
  };

  root.DynamicMatrixUI = apiObj;
  if (typeof module !== 'undefined' && module.exports) module.exports = apiObj;
})(typeof window === 'undefined' ? globalThis : window);
