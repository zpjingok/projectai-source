const assert = require('node:assert/strict');
const { fetchBarsDataset, clear, stats, MAX_BYTES } = require('../static/bars-dataset-cache.js');

const response = (status, body, etag = null, length = null) => ({
  status, ok: status >= 200 && status < 300, statusText: status === 200 ? 'OK' : 'Not Modified',
  headers: { get(name) { return name.toLowerCase() === 'etag' ? etag : name.toLowerCase() === 'content-length' ? String(length) : null; } },
  async json() { if (body instanceof Error) throw body; return body; },
});
const deferred = () => { let resolve; let reject; const promise = new Promise((res, rej) => { resolve = res; reject = rej; }); return { promise, resolve, reject }; };
const ds = (contract_id, timeframe, extra = {}) => ({ contract_id, timeframe, dataset_id: 'fixture-v1', bars: [], ...extra });

(async () => {
  clear();
  const first = ds('A', '1d', { dataset_id: 'v1', bars: [{ time: 1 }] });
  const calls = [];
  const fetcher = async (_url, options) => {
    calls.push(options);
    return calls.length === 1 ? response(200, first, '"v1"', 23) : response(304, null, '"v1"', 0);
  };
  const one = await fetchBarsDataset('/api/bars?contract_id=A&timeframe=1d', {}, fetcher);
  const two = await fetchBarsDataset('/api/bars?contract_id=A&timeframe=1d', {}, fetcher);
  assert.equal(one, first);
  assert.equal(two, first, '304 reuses the already parsed object by identity');
  assert.equal(calls[0].cache, 'no-store');
  assert.equal(calls[1].headers.get('If-None-Match'), '"v1"');

  const revised = ds('A', '1d', { dataset_id: 'v2', bars: [{ time: 1, close: 2 }] });
  let revisionCall = 0;
  const revisedFetcher = async () => ++revisionCall === 1
    ? response(200, revised, '"v2"', 25) : response(304, null, '"v2"', 0);
  const changed = await fetchBarsDataset('/api/bars?contract_id=A&timeframe=1d', {}, revisedFetcher);
  assert.equal(changed, revised, 'a 200 replaces the prior object and validator');

  clear();
  let requestCount = 0;
  const firstB = ds('B', '1d', { dataset_id: 'v1', bars: [{ time: 2 }] });
  const empty304 = async (_url, options) => {
    assert.equal(options.headers.has('If-None-Match'), false, 'retry after a cacheless 304 is unconditional');
    return response(200, firstB, '"v1"', 23);
  };
  // Simulate a cacheless 304 on the initial conditional request, then a successful unconditional retry.
  requestCount = 0;
  const cacheless = await fetchBarsDataset('/api/bars?contract_id=B&timeframe=1d', {}, async (_url, options) => {
    requestCount++;
    if (requestCount === 1) return response(304, null, '"v1"', 0);
    return empty304(_url, options);
  });
  assert.equal(cacheless, firstB);
  assert.equal(requestCount, 2);

  const firstC = ds('C', '1d', { dataset_id: 'v1', bars: [{ time: 3 }] });
  await fetchBarsDataset('/api/bars?contract_id=C&timeframe=1d', {}, async () => response(200, firstC, '"v1"', 23));
  await assert.rejects(fetchBarsDataset('/api/bars?contract_id=C&timeframe=1d', {}, async (_url, options) => {
    assert.equal(options.headers.get('If-None-Match'), '"v1"');
    return response(503, { error: 'offline' });
  }), /503.*offline/, 'a failed conditional fetch rejects instead of returning stale cached data');

  clear();
  const pending = deferred();
  const controller = new AbortController();
  const cancelled = fetchBarsDataset('/api/bars?contract_id=RACE&timeframe=1d', { signal: controller.signal }, () => pending.promise);
  controller.abort();
  pending.resolve(response(200, first, '"stale"', 23));
  await assert.rejects(cancelled, error => error.name === 'AbortError');
  assert.equal(stats().size, 0, 'a cancelled response cannot populate the client cache');

  clear();
  const oldRequest = deferred();
  const newer = ds('RACE2', '1d', { dataset_id: 'new', bars: [{ time: 2 }] });
  const old = ds('RACE2', '1d', { dataset_id: 'old', bars: [{ time: 1 }] });
  const firstRace = fetchBarsDataset('/api/bars?contract_id=RACE2&timeframe=1d', {}, () => oldRequest.promise);
  const secondRace = await fetchBarsDataset('/api/bars?contract_id=RACE2&timeframe=1d', {}, async () => response(200, newer, '"new"', 20));
  oldRequest.resolve(response(200, old, '"old"', 20));
  assert.equal(await firstRace, old, 'a stale caller can finish but cannot replace the newer cache entry');
  assert.equal(secondRace, newer);
  const revalidatedRace = await fetchBarsDataset('/api/bars?contract_id=RACE2&timeframe=1d', {}, async (_url, options) => {
    assert.equal(options.headers.get('If-None-Match'), '"new"');
    return response(304, null, '"new"', 0);
  });
  assert.equal(revalidatedRace, newer);

  clear();
  await fetchBarsDataset('/api/bars?contract_id=MISMATCH304&timeframe=1d', {}, async () =>
    response(200, ds('MISMATCH304', '1d', { dataset_id: 'v1' }), '"v1"', 20));
  let mismatchRequests = 0;
  const refreshedAfterMismatch = ds('MISMATCH304', '1d', { dataset_id: 'v2' });
  const afterBad304 = await fetchBarsDataset('/api/bars?contract_id=MISMATCH304&timeframe=1d', { headers: { 'If-None-Match': '"caller-value"' } }, async (_url, options) => {
    mismatchRequests++;
    if (mismatchRequests === 1) {
      assert.equal(options.headers.get('If-None-Match'), '"v1"');
      return response(304, null, '"wrong"', 0);
    }
    assert.equal(options.headers.has('If-None-Match'), false, 'the unconditional retry removes caller validators too');
    return response(200, refreshedAfterMismatch, '"v2"', 20);
  });
  assert.equal(afterBad304, refreshedAfterMismatch);
  assert.equal(mismatchRequests, 2);

  clear();
  for (let i = 0; i < 5; i++) {
    const url = '/api/bars?contract_id=LRU' + i + '&timeframe=1d';
    await fetchBarsDataset(url, {}, async () => response(200, ds('LRU' + i, '1d', { dataset_id: String(i) }), '"' + i + '"', 1));
  }
  assert.equal(stats().size, 4, 'the cache keeps at most four URLs');
  assert.equal(stats().keys.includes('/api/bars?contract_id=LRU0&timeframe=1d'), false, 'least recently used URL is evicted');
  assert.ok(stats().accountedBytes <= MAX_BYTES);

  clear();
  const large = await fetchBarsDataset('/api/bars?contract_id=LARGE&timeframe=1d', {}, async () =>
    response(200, ds('LARGE', '1d', { dataset_id: 'large' }), '"large"', MAX_BYTES + 1));
  assert.equal(large.dataset_id, 'large');
  assert.equal(stats().size, 0, 'over-budget payloads are returned but not cached');

  await assert.rejects(fetchBarsDataset('/api/bars?contract_id=BAD&timeframe=1d', {}, async () =>
    response(200, { dataset_id: 'bad', bars: [] }, '"bad"', 1)), /requested contract and timeframe/,
  'mismatched dataset identity is rejected');
  await assert.rejects(fetchBarsDataset('/api/bars?contract_id=BAD&timeframe=1d', {}, async () =>
    response(200, { dataset_id: 'bad', bars: null }, '"bad"', 1)), /requested contract and timeframe/,
  'a non-array bars field is rejected');
})().catch(error => { console.error(error); process.exitCode = 1; });
