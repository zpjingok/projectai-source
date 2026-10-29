(function (root, factory) {
  const api = factory();
  if (typeof module === 'object' && module.exports) module.exports = api;
  if (root) root.BarsDatasetCache = api;
})(typeof globalThis !== 'undefined' ? globalThis : this, function () {
  'use strict';

  const MAX_ENTRIES = 4;
  const MAX_BYTES = 48 * 1024 * 1024;
  const entries = new Map();
  const pendingByKey = new Map();
  let accountedBytes = 0;

  function getHeader(headers, name) {
    if (!headers) return null;
    if (typeof headers.get === 'function') return headers.get(name);
    const key = Object.keys(headers).find(candidate => candidate.toLowerCase() === name.toLowerCase());
    return key ? headers[key] : null;
  }

  function remember(key, entry, requestToken) {
    if (pendingByKey.get(key) !== requestToken) return;
    if (entries.has(key)) {
      accountedBytes -= entries.get(key).bytes;
      entries.delete(key);
    }
    if (!entry) return;
    if (!Number.isSafeInteger(entry.bytes) || entry.bytes < 0 || entry.bytes > MAX_BYTES) return;
    while (entries.size >= MAX_ENTRIES || accountedBytes + entry.bytes > MAX_BYTES) {
      const oldest = entries.keys().next().value;
      if (oldest === undefined) break;
      accountedBytes -= entries.get(oldest).bytes;
      entries.delete(oldest);
    }
    entries.set(key, entry);
    accountedBytes += entry.bytes;
  }

  async function fetchBarsDataset(url, options = {}, fetchImpl) {
    const fetcher = fetchImpl || options.fetch || (typeof fetch === 'function' ? fetch : null);
    if (!fetcher) throw new Error('fetch is unavailable');
    const cacheKey = String(url);
    const requestToken = Symbol(cacheKey);
    pendingByKey.set(cacheKey, requestToken);
    const cached = entries.get(cacheKey) || null;
    if (cached) {
      entries.delete(cacheKey);
      entries.set(cacheKey, cached);
    }
    const signal = options.signal;
    const request = async (etag) => {
      const headers = new Headers(options.headers || {});
      if (etag) headers.set('If-None-Match', etag);
      else headers.delete('If-None-Match');
      const response = await fetcher(url, { ...options, fetch: undefined, headers, cache: 'no-store' });
      if (signal?.aborted) throw Object.assign(new Error('The operation was aborted'), { name: 'AbortError' });
      if (response.status === 304) {
        const responseEtag = getHeader(response.headers, 'ETag');
        if (cached && etag === cached.etag && (!responseEtag || responseEtag === cached.etag)) return cached.dataset;
        return null;
      }
      if (!response.ok) {
        let detail = '';
        try { const body = await response.json(); detail = body?.error || body?.message || ''; } catch (_) {}
        const error = new Error(String(response.status) + ' ' + String(response.statusText || '') + (detail ? ': ' + detail : ''));
        error.status = response.status;
        throw error;
      }
      const dataset = await response.json();
      if (signal?.aborted) throw Object.assign(new Error('The operation was aborted'), { name: 'AbortError' });
      const params = new URL(String(url), typeof location !== 'undefined' ? location.href : 'http://localhost').searchParams;
      const requestedContract = params.get('contract_id');
      const requestedTimeframe = params.get('timeframe');
      if (!dataset || typeof dataset !== 'object' || Array.isArray(dataset) || typeof dataset.dataset_id !== 'string'
          || !dataset.dataset_id || !Array.isArray(dataset.bars)
          || (requestedContract != null && dataset.contract_id !== requestedContract)
          || (requestedTimeframe != null && dataset.timeframe !== requestedTimeframe)) {
        throw new Error('Invalid bars dataset response for the requested contract and timeframe ('
          + String(dataset?.contract_id) + '/' + String(dataset?.timeframe) + ' vs '
          + String(requestedContract) + '/' + String(requestedTimeframe) + ')');
      }
      const etagValue = getHeader(response.headers, 'ETag');
      const contentLengthHeader = getHeader(response.headers, 'Content-Length');
      const contentLength = contentLengthHeader != null && /^\d+$/.test(String(contentLengthHeader).trim())
        ? Number(String(contentLengthHeader).trim()) : NaN;
      if (etagValue && Number.isSafeInteger(contentLength) && contentLength >= 0 && contentLength <= MAX_BYTES) {
        remember(cacheKey, { dataset, etag: etagValue, bytes: contentLength }, requestToken);
      } else {
        remember(cacheKey, null, requestToken);
      }
      return dataset;
    };

    try {
      let result = await request(cached?.etag || null);
      if (result) return result;
      // A 304 without a local object cannot be used. Retry this URL once without a validator.
      result = await request(null);
      if (!result) throw new Error('Server returned 304 without a cached dataset after an unconditional retry');
      return result;
    } finally {
      if (pendingByKey.get(cacheKey) === requestToken) pendingByKey.delete(cacheKey);
    }
  }

  function clear() { entries.clear(); pendingByKey.clear(); accountedBytes = 0; }
  function stats() { return { size: entries.size, accountedBytes, keys: [...entries.keys()] }; }
  return { fetchBarsDataset, clear, stats, MAX_ENTRIES, MAX_BYTES };
});
