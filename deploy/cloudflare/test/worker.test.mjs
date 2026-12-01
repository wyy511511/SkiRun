import test from 'node:test';
import assert from 'node:assert/strict';
import worker from '../src/worker.mjs';

const bytes = new TextEncoder().encode('0123456789');
const uploaded = new Date('2026-11-17T12:00:00.000Z');
const metadata = {size: bytes.length, httpEtag: '"version-one"', uploaded,
  writeHttpMetadata(headers) { headers.set('Content-Type', 'application/octet-stream'); }};
function setup({missing = false, noBody = false} = {}) {
  const calls = [];
  const MEDIA = {
    async head(key) { calls.push(['head', key]); return missing ? null : {...metadata}; },
    async get(key, options) {
      calls.push(['get', key, options]);
      if (missing) return null;
      const range = options.range;
      const slice = range ? bytes.subarray(range.offset, range.offset + range.length) : bytes;
      return {...metadata, ...(range ? {range} : {}), ...(noBody ? {} : {
        body: new ReadableStream({start(controller) { controller.enqueue(slice); controller.close(); }}),
      }), arrayBuffer() { throw new Error('Worker must not buffer an R2 object'); }};
    },
  };
  const assets = {
    '/findings.html': '<html>Findings</html>',
    '/robots.txt': 'User-agent: *\nDisallow: /\n',
    '/data/initial-annotations.json': JSON.stringify({starts: {'6': {status: 'ok'}}}),
    '/data/initial-moments.json': JSON.stringify({moments: [{id: 'M1'}]}),
    '/data/runs.js': 'window.SG = {"runs":[{"bib":6,"clip_start":100,"clip_dur":30,"clip":"clips/sg_bib06.mp4"}]};',
    '/dh/data/initial-annotations.json': JSON.stringify({starts: {}}),
    '/dh/data/initial-moments.json': JSON.stringify({moments: []}),
    '/dh/data/runs.js': 'window.SG = {"runs":[{"bib":3,"clip_start":200,"clip_dur":40,"clip":"clips/dh_run03.mp4"}]};',
    '/downhill/data/initial-annotations.json': JSON.stringify({starts: {}}),
    '/downhill/data/initial-moments.json': JSON.stringify({moments: []}),
    '/downhill/data/runs.js': 'window.SG = {"runs":[{"bib":11,"clip_start":300,"clip_dur":50,"clip":"clips/dh_bib11.mp4"}]};',
    '/report.html': '<html>Report</html>',
  };
  const ASSETS = {async fetch(req) {
    const path = new URL(req.url).pathname;
    return path in assets ? new Response(assets[path]) : new Response('static', {status: path === '/' ? 200 : 404});
  }};
  return {env: {MEDIA, ASSETS}, calls, assets};
}
function request(path = '/clips/sg_bib06.mp4', headers = {}, method = 'GET') {
  return new Request(`https://demo.example${path}`, {method, headers});
}

test('full videos are streamed and expose video metadata', async () => {
  const {env, calls} = setup(); const res = await worker.fetch(request(), env);
  assert.equal(res.status, 200); assert.equal(res.headers.get('Content-Type'), 'video/mp4');
  assert.equal(res.headers.get('Content-Length'), '10'); assert.equal(res.headers.get('Accept-Ranges'), 'bytes');
  assert.equal(await res.text(), '0123456789'); assert.ok(calls[1][2].onlyIf instanceof Headers);
});
for (const [range, expected, contentRange] of [
  ['bytes=2-5', '2345', 'bytes 2-5/10'], ['bytes=8-', '89', 'bytes 8-9/10'],
  ['bytes=-3', '789', 'bytes 7-9/10'], ['bytes=-100', '0123456789', 'bytes 0-9/10'],
  ['bytes=0-999', '0123456789', 'bytes 0-9/10'], ['bytes=0-0', '0', 'bytes 0-0/10'],
]) test(`R2 range ${range}`, async () => {
  const {env, calls} = setup(); const res = await worker.fetch(request(undefined, {Range: range}), env);
  assert.equal(res.status, 206); assert.equal(res.headers.get('Content-Range'), contentRange);
  assert.equal(res.headers.get('Content-Length'), String(expected.length)); assert.equal(await res.text(), expected);
  assert.ok(calls[1][2].range); // The byte range reaches R2 rather than a full read followed by slice.
});
for (const range of ['bytes=10-', 'bytes=3-1', 'bytes=-0', 'bytes=-', 'bytes=0-1,4-5', 'bytes=99999999999999999999-', 'nonsense'])
  test(`reject unsatisfiable or unsupported range ${range}`, async () => {
    const {env, calls} = setup(); const res = await worker.fetch(request(undefined, {Range: range}), env);
    assert.equal(res.status, 416); assert.equal(res.headers.get('Content-Range'), 'bytes */10');
    assert.equal(calls.filter(c => c[0] === 'get').length, 0);
  });
test('HEAD ignores Range and never fetches a body', async () => {
  const {env, calls} = setup(); const res = await worker.fetch(request(undefined, {Range: 'bytes=2-3'}, 'HEAD'), env);
  assert.equal(res.status, 200); assert.equal(res.headers.get('Content-Length'), '10');
  assert.equal(await res.text(), ''); assert.equal(calls.length, 1);
});
for (const [headers, status] of [
  [{'If-None-Match': '"version-one"'}, 304], [{'If-None-Match': 'W/"version-one"'}, 304],
  [{'If-Modified-Since': uploaded.toUTCString()}, 304], [{'If-Match': '"wrong"'}, 412],
  [{'If-Match': 'W/"version-one"'}, 412], [{'If-Unmodified-Since': 'Mon, 16 Nov 2026 12:00:00 GMT'}, 412],
]) test(`HTTP conditions produce ${status}: ${JSON.stringify(headers)}`, async () => {
  const {env} = setup(); const res = await worker.fetch(request(undefined, headers), env);
  assert.equal(res.status, status); assert.equal(await res.text(), '');
});
test('conditional precedence is preserved before and inside R2', async () => {
  const {env, calls} = setup();
  const res = await worker.fetch(request(undefined, {'If-None-Match': '"other"', 'If-Modified-Since': uploaded.toUTCString(),
    'If-Match': '"version-one"', 'If-Unmodified-Since': 'Mon, 16 Nov 2026 12:00:00 GMT'}), env);
  assert.equal(res.status, 200); assert.equal(calls[1][2].onlyIf.has('If-Modified-Since'), false);
  assert.equal(calls[1][2].onlyIf.has('If-Unmodified-Since'), false);
});
test('If-Range matches allow ranges; a stale validator yields the full representation', async () => {
  for (const [validator, status] of [['"version-one"', 206], [uploaded.toUTCString(), 206], ['"old"', 200], ['W/"version-one"', 200]]) {
    const {env, calls} = setup(); const res = await worker.fetch(request(undefined, {Range: 'bytes=2-3', 'If-Range': validator}), env);
    assert.equal(res.status, status); assert.equal(calls[1][2].onlyIf.has('If-Range'), false);
    if (status === 200) assert.equal(calls[1][2].range, undefined);
  }
});
test('an R2 conditional failure after head does not produce success', async () => {
  const {env} = setup({noBody: true}); const res = await worker.fetch(request(), env);
  assert.equal(res.status, 412);
});
test('missing media and bindings are explicit', async () => {
  assert.equal((await worker.fetch(request(), {})).status, 503);
  assert.equal((await worker.fetch(request(), setup({missing: true}).env)).status, 404);
});
test('initial annotations and moments preserve the local API shapes', async () => {
  const {env} = setup();
  assert.deepEqual(await (await worker.fetch(request('/api/annotations'), env)).json(), {starts: {'6': {status: 'ok'}}});
  assert.deepEqual(await (await worker.fetch(request('/api/moments'), env)).json(), {moments: [{id: 'M1'}]});
});
test('missing or malformed snapshots are not reported as empty successful data', async () => {
  const {env, assets} = setup(); delete assets['/data/initial-annotations.json'];
  assert.equal((await worker.fetch(request('/api/annotations'), env)).status, 503);
  assets['/data/initial-annotations.json'] = '<html>fallback</html>';
  assert.equal((await worker.fetch(request('/api/annotations'), env)).status, 503);
});
test('all writes fail closed even if a caller sends a token', async () => {
  const {env} = setup();
  for (const path of ['/api/annotations', '/api/moments', '/api/realign', '/clips/sg_bib06.mp4']) {
    const res = await worker.fetch(request(path, {Authorization: 'Bearer arbitrary'}, 'POST'), env);
    assert.equal(res.status, 405); assert.equal((await res.json()).error, 'read_only_demo');
  }
});
test('frame lookup uses the local Python cache key and streams precomputed JPEGs', async () => {
  const {env, calls} = setup(); const res = await worker.fetch(request('/api/frame?bib=6&t=101&w=240'), env);
  assert.equal(res.status, 200); assert.equal(res.headers.get('Content-Type'), 'image/jpeg');
  assert.equal(calls[0][1], 'thumbs/b06_59_240.jpg');
});
test('missing frames explicitly report unavailable dynamic extraction', async () => {
  const res = await worker.fetch(request('/api/frame?bib=6&t=101&w=240'), setup({missing: true}).env);
  assert.equal(res.status, 501); assert.equal((await res.json()).error, 'frame_not_precomputed');
});
test('invalid frame requests do not reach R2', async () => {
  const {env, calls} = setup();
  for (const path of ['/api/frame?bib=6&t=NaN', '/api/frame?bib=6&t=101&w=999', '/api/frame?bib=6', '/api/frame?bib=6&t=0'])
    assert.ok((await worker.fetch(request(path), env)).status >= 400);
  assert.equal(calls.length, 0);
});
test('capabilities disclose read-only status and absent compute', async () => {
  const {env} = setup(); const d = await (await worker.fetch(request('/api/capabilities'), env)).json();
  assert.equal(d.mode, 'read-only'); assert.equal(d.annotations.write, false);
  assert.equal(d.alignment.available, false); assert.equal(d.frames.generate, false);
});
test('only public packaged files are served, never local Python or arbitrary R2 keys', async () => {
  const {env, calls} = setup();
  assert.equal((await worker.fetch(request('/'), env)).status, 200);
  assert.equal((await worker.fetch(request('/findings.html'), env)).status, 200);
  assert.equal((await worker.fetch(request('/robots.txt'), env)).status, 200);
  for (const path of ['/serve.py', '/.env', '/analysis/data/private.json', '/clips/secret.mp4', '/clips/sg_bib07.mp4', '/api/unknown'])
    assert.equal((await worker.fetch(request(path), env)).status, 404);
  assert.equal(calls.length, 0);
});
test('storage exceptions are converted into an honest unavailable response', async () => {
  const {env} = setup(); env.MEDIA.head = async () => { throw new Error('private provider details'); };
  const res = await worker.fetch(request(), env);
  assert.equal(res.status, 503); assert.doesNotMatch(await res.text(), /private provider/);
});
test('a second data set under /dh/ reads its own manifest and its own R2 keys', async () => {
  const {env, calls} = setup();
  const clip = await worker.fetch(request('/dh/clips/dh_run03.mp4', {Range: 'bytes=2-5'}), env);
  assert.equal(clip.status, 206); assert.equal(await clip.text(), '2345'); assert.equal(calls[0][1], 'dh/clips/dh_run03.mp4');
  const frame = await worker.fetch(request('/dh/api/frame?bib=3&t=201&w=240'), env);
  assert.equal(frame.status, 200); assert.equal(calls.at(-1)[1], 'dh/thumbs/b03_59_240.jpg');
  assert.deepEqual(await (await worker.fetch(request('/dh/api/annotations'), env)).json(), {starts: {}});
  assert.deepEqual(await (await worker.fetch(request('/dh/api/moments'), env)).json(), {moments: []});
  assert.equal((await worker.fetch(request('/dh/api/annotations', {}, 'POST'), env)).status, 405);
});
test('data sets do not leak into each other, and unknown prefixes are refused', async () => {
  const {env, calls} = setup();
  for (const path of ['/dh/clips/sg_bib06.mp4', '/clips/dh_run03.mp4', '/dh/api/frame?bib=6&t=101&w=240', '/xx/clips/sg_bib06.mp4', '/dh/serve.py'])
    assert.equal((await worker.fetch(request(path), env)).status, 404, path);
  assert.equal(calls.length, 0);
});

test('the Downhill page under /downhill/ has its own manifest and R2 keys, and the report is served', async () => {
  const {env, calls} = setup();
  const clip = await worker.fetch(request('/downhill/clips/dh_bib11.mp4', {Range: 'bytes=0-3'}), env);
  assert.equal(clip.status, 206); assert.equal(await clip.text(), '0123'); assert.equal(calls[0][1], 'downhill/clips/dh_bib11.mp4');
  assert.match(clip.headers.get('Server-Timing'), /manifest;dur=\d+, r2head;dur=\d+, r2get;dur=\d+/);
  const frame = await worker.fetch(request('/downhill/api/frame?bib=11&t=301&w=240'), env);
  assert.equal(frame.status, 200); assert.equal(calls.at(-1)[1], 'downhill/thumbs/b11_59_240.jpg');
  assert.equal((await worker.fetch(request('/downhill/api/capabilities'), env)).status, 200);
  assert.equal((await worker.fetch(request('/downhill/clips/dh_run03.mp4'), env)).status, 404);    // a clip of the other data set
  assert.equal(await (await worker.fetch(request('/report.html'), env)).text(), '<html>Report</html>');
});

// Regression, 2026-11-30: the run list used to be kept as a promise shared by all requests. When the request that
// started the read was cancelled by the browser, every later media request of that data set got 503.
test('the run list is read by each request until one read has finished, then kept', async () => {
  const {env} = setup(); let reads = 0; const real = env.ASSETS.fetch;
  env.ASSETS = {async fetch(req) { if (new URL(req.url).pathname === '/data/runs.js') reads++; return real(req); }};
  const both = await Promise.all([worker.fetch(request(undefined, {Range: 'bytes=0-1'}), env), worker.fetch(request(undefined, {Range: 'bytes=0-1'}), env)]);
  assert.deepEqual(both.map(r => r.status), [206, 206]); assert.equal(reads, 2);
  assert.equal((await worker.fetch(request(undefined, {Range: 'bytes=0-1'}), env)).status, 206); assert.equal(reads, 2);
  assert.equal((await worker.fetch(request('/api/frame?bib=6&t=101&w=240'), env)).status, 200); assert.equal(reads, 2);
});
test('a run-list read that never finishes, or fails, does not affect later requests', async () => {
  const {env} = setup(); const real = env.ASSETS.fetch; let n = 0;
  env.ASSETS = {fetch(req) {
    if (new URL(req.url).pathname !== '/data/runs.js') return real(req);
    n++; return n === 1 ? new Promise(() => {}) : n === 2 ? Promise.reject(new Error('cancelled')) : real(req);   // 1: its request was cancelled; 2: fails
  }};
  worker.fetch(request(), env);                                  // never answers, like a cancelled request
  const failed = await worker.fetch(request(), env);
  assert.equal(failed.status, 503); assert.equal(failed.headers.get('Retry-After'), '1');
  const res = await Promise.race([worker.fetch(request(undefined, {Range: 'bytes=2-5'}), env), new Promise(ok => setTimeout(() => ok(null), 2000))]);
  assert.ok(res, 'the third request must not wait for the first one'); assert.equal(res.status, 206); assert.equal(await res.text(), '2345');
});
