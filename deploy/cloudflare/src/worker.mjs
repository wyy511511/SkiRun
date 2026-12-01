/** Read-only Cloudflare adapter. ASSETS serves the packaged app; MEDIA is R2.
 * Video bodies are streamed from R2, never materialized in Worker memory.
 * Python/ffmpeg landmark search and frame extraction are deliberately unavailable.
 */
const FPS = 60000 / 1001;
const WIDTHS = new Set([160, 240, 320, 480]);
const SNAPSHOTS = {
  '/api/annotations': ['/data/initial-annotations.json', 'starts'],
  '/api/moments': ['/data/initial-moments.json', 'moments'],
};
const STATIC_PATHS = new Set(['/', '/index.html', '/report.html', '/zauchensee.html', '/findings.html', '/robots.txt', '/data/runs.js', '/data/landmarks.js', '/data/start_views.js']);
// A second data set lives under its own path prefix: /dh/... -> assets /dh/..., R2 keys dh/...
const DATASETS = new Set(['downhill', 'dh']);   // downhill = the Downhill page; dh = the frozen blind-test snapshot

function json(data, status = 200, extra = {}, head = false) {
  return new Response(head ? null : JSON.stringify(data), {status, headers: {
    'Content-Type': 'application/json; charset=utf-8', 'Cache-Control': 'no-store',
    'X-Content-Type-Options': 'nosniff', ...extra,
  }});
}

function preconditionStatus(headers, object) {
  const etag = object.httpEtag;
  const matches = (value, weak) => value.split(',').some(tag => {
    tag = tag.trim();
    return tag === '*' || (weak ? tag.replace(/^W\//, '') === etag.replace(/^W\//, '') : tag === etag && !tag.startsWith('W/'));
  });
  const modified = Math.floor(new Date(object.uploaded).getTime() / 1000) * 1000;
  const im = headers.get('If-Match'), ius = headers.get('If-Unmodified-Since');
  if (im && !matches(im, false)) return 412;
  if (!im && ius && Number.isFinite(Date.parse(ius)) && modified > Date.parse(ius)) return 412;
  const inm = headers.get('If-None-Match'), ims = headers.get('If-Modified-Since');
  if (inm && matches(inm, true)) return 304;
  if (!inm && ims && Number.isFinite(Date.parse(ims)) && modified <= Date.parse(ims)) return 304;
  return null;
}

function httpMetadata(object, contentType) {
  const headers = new Headers();
  object.writeHttpMetadata?.(headers);
  headers.set('Content-Type', contentType);
  headers.set('ETag', object.httpEtag);
  headers.set('Last-Modified', new Date(object.uploaded).toUTCString());
  headers.set('Accept-Ranges', 'bytes');
  headers.set('X-Content-Type-Options', 'nosniff');
  headers.set('Cache-Control', 'public, max-age=3600');
  // Byte ranges refer to the stored bytes, not a transformed representation.
  headers.delete('Content-Encoding');
  return headers;
}

function byteRange(value, size) {
  const match = /^bytes=(\d*)-(\d*)$/.exec(value.trim());
  if (!match || (!match[1] && !match[2]) || size === 0) return null;
  let start, end;
  if (!match[1]) {
    const suffix = Number(match[2]);
    if (!Number.isSafeInteger(suffix) || suffix <= 0) return null;
    start = Math.max(0, size - suffix); end = size - 1;
  } else {
    start = Number(match[1]); end = match[2] ? Number(match[2]) : size - 1;
    if (!Number.isSafeInteger(start) || !Number.isSafeInteger(end) || start >= size || end < start) return null;
    end = Math.min(end, size - 1);
  }
  return {offset: start, length: end - start + 1};
}

function ifRangeMatches(value, object) {
  if (value.startsWith('"') || value.startsWith('W/')) return !value.startsWith('W/') && value === object.httpEtag;
  const date = Date.parse(value);
  return Number.isFinite(date) && Math.floor(new Date(object.uploaded).getTime() / 1000) * 1000 <= date;
}

export async function serveMedia(request, env, key, contentType, missingStatus = 404, timing = []) {
  if (!env.MEDIA) return json({error: 'media_not_configured', message: 'The MEDIA R2 binding is not configured.'}, 503);
  const t0 = Date.now();
  const meta = await env.MEDIA.head(key);
  const t1 = Date.now();
  if (!meta) return json({error: missingStatus === 501 ? 'frame_not_precomputed' : 'media_not_found',
    message: missingStatus === 501 ? 'This frame is not precomputed. Dynamic ffmpeg extraction is not configured.' : 'This media object is not uploaded.'}, missingStatus);
  const headers = httpMetadata(meta, contentType);
  const status = preconditionStatus(request.headers, meta);
  if (status) return new Response(null, {status, headers});
  // HTTP Range applies to GET only. HEAD describes the full representation.
  if (request.method === 'HEAD') {
    headers.set('Content-Length', String(meta.size));
    return new Response(null, {status: 200, headers});
  }
  let range;
  const rangeHeader = request.headers.get('Range'), ifRange = request.headers.get('If-Range');
  if (rangeHeader && (!ifRange || ifRangeMatches(ifRange, meta))) {
    range = byteRange(rangeHeader, meta.size);
    if (!range) {
      headers.set('Content-Range', `bytes */${meta.size}`);
      return new Response(null, {status: 416, headers});
    }
  }
  // R2 handles the condition and byte-range read; no full-file get/slice/buffering.
  const onlyIf = new Headers(request.headers);
  onlyIf.delete('If-Range'); // R2 does not implement this header; handled above.
  // HTTP precondition precedence: If-Match overrides IUS, If-None-Match overrides IMS.
  if (onlyIf.has('If-Match')) onlyIf.delete('If-Unmodified-Since');
  if (onlyIf.has('If-None-Match')) onlyIf.delete('If-Modified-Since');
  const object = await env.MEDIA.get(key, {onlyIf, ...(range ? {range} : {})});
  if (!object) return json({error: 'media_not_found'}, 404);
  const actualHeaders = httpMetadata(object, contentType);
  // Where the wait before the first byte went (shown in the browser's network panel under "Timing").
  actualHeaders.set('Server-Timing', [...timing, `r2head;dur=${t1 - t0}`, `r2get;dur=${Date.now() - t1}`].join(', '));
  if (!object.body) return new Response(null, {status: preconditionStatus(request.headers, object) || 412, headers: actualHeaders});
  if (range) {
    const actual = object.range || range;
    const offset = actual.offset ?? Math.max(0, object.size - actual.suffix);
    const length = actual.length ?? Math.min(actual.suffix, object.size);
    actualHeaders.set('Content-Range', `bytes ${offset}-${offset + length - 1}/${object.size}`);
    actualHeaders.set('Content-Length', String(length));
  } else actualHeaders.set('Content-Length', String(object.size));
  return new Response(object.body, {status: range ? 206 : 200, headers: actualHeaders});
}

async function asset(request, env, path) {
  if (!env.ASSETS) return null;
  const url = new URL(request.url); url.pathname = path; url.search = '';
  return env.ASSETS.fetch(new Request(url, {method: 'GET'}));
}

// The run list is a static asset: it changes only with a new deployment, and a deployment starts fresh isolates.
// So the parsed list is kept per isolate and data set, not read on every video or thumbnail request.
// Only a finished list is kept, never the promise of a read that is still under way. A promise belongs to the
// request that started it: when the browser cancels that request (it does so on every jump in a video), the read
// is cancelled with it, and every later request waiting on the same promise fails. Keeping the promise made the
// isolate answer 503 to all media requests of that data set until it was replaced (seen on 2026-11-30).
const MANIFESTS = new WeakMap(); // ASSETS binding -> Map(base -> runs)

async function readRuns(request, env, base) {
  const response = await asset(request, env, base + '/data/runs.js');
  if (!response?.ok) throw new Error('run manifest unavailable');
  const data = JSON.parse((await response.text()).replace(/^\s*window\.SG\s*=\s*/, '').replace(/;\s*$/, ''));
  if (!Array.isArray(data.runs)) throw new Error('run manifest invalid');
  return data.runs;
}

async function loadRuns(request, env, base = '') {
  const binding = env.ASSETS;
  if (!binding || typeof binding !== 'object') return readRuns(request, env, base);
  let byBase = MANIFESTS.get(binding);
  if (!byBase) MANIFESTS.set(binding, byBase = new Map());
  const kept = byBase.get(base);
  if (kept) return kept;
  const runs = await readRuns(request, env, base);   // each request that arrives before the list is kept reads it itself
  byBase.set(base, runs);
  return runs;
}

async function frame(request, env, base = '', keys = '') {
  const params = new URL(request.url).searchParams;
  const bib = Number(params.get('bib')), t = Number(params.get('t')), w = Number(params.get('w') || 240);
  if (!params.has('bib') || !params.has('t') || !Number.isInteger(bib) || bib < 1 || bib > 99 || !Number.isFinite(t) || !WIDTHS.has(w))
    return json({error: 'invalid_frame_request'}, 400);
  let runs; const t0 = Date.now();
  try { runs = await loadRuns(request, env, base); }
  catch (error) { console.error('invalid_run_manifest', base, String(error?.message || error)); return json({error: 'invalid_run_manifest'}, 503, {'Retry-After': '1'}); }
  const run = runs.find(r => r.bib === bib);
  const k = run ? Math.floor((t - run.clip_start) * FPS + 1e-6) : -1;
  if (!run || k < 1 || k > Math.floor(run.clip_dur * FPS) - 2) return json({error: 'frame_outside_clip'}, 404);
  return serveMedia(request, env, `${keys}thumbs/b${String(bib).padStart(2, '0')}_${k}_${w}.jpg`, 'image/jpeg', 501, [`manifest;dur=${Date.now() - t0}`]);
}

export default {
  async fetch(request, env) {
    let path = new URL(request.url).pathname; const head = request.method === 'HEAD';
    const ds = /^\/([a-z0-9]+)(\/.*)?$/.exec(path);
    let base = '', keys = '';
    if (ds && DATASETS.has(ds[1])) { base = '/' + ds[1]; keys = ds[1] + '/'; path = ds[2] || '/'; }
    if (!['GET', 'HEAD'].includes(request.method)) return json({error: 'read_only_demo',
      message: 'This deployment is read-only. Saving annotations, deleting moments and recomputing alignment are not configured.'}, 405, {Allow: 'GET, HEAD'});
    try {
      if (path === '/api/capabilities') return json({mode: 'read-only', annotations: {read: true, write: false},
        moments: {read: true, write: false}, alignment: {available: false, reason: 'python_worker_not_configured'},
        frames: {precomputed: Boolean(env.MEDIA), generate: false}, media: Boolean(env.MEDIA)}, 200, {}, head);
      if (SNAPSHOTS[path]) {
        const [file, key] = SNAPSHOTS[path], response = await asset(request, env, base + file);
        if (!response?.ok) return json({error: 'snapshot_not_configured', resource: key}, 503, {}, head);
        let data;
        try { data = await response.json(); } catch { return json({error: 'invalid_snapshot'}, 503, {}, head); }
        if (!data || typeof data !== 'object' || !(key in data)) return json({error: 'invalid_snapshot'}, 503, {}, head);
        return json(data, 200, {}, head);
      }
      if (path === '/api/frame') return await frame(request, env, base, keys);
      if (/^\/clips\/(?:sg|dh)_(?:bib|run)\d{2,3}\.mp4$/.test(path)) {
        const t0 = Date.now(), runs = await loadRuns(request, env, base);
        if (!runs.some(run => run.clip === path.slice(1))) return json({error: 'run_not_published'}, 404, {}, head);
        return await serveMedia(request, env, keys + path.slice(1), 'video/mp4', 404, [`manifest;dur=${Date.now() - t0}`]);
      }
      if (path.startsWith('/api/')) return json({error: 'unknown_endpoint'}, 404, {}, head);
      // Keep local Python, caches, secrets and arbitrary R2 keys inaccessible.
      if (!STATIC_PATHS.has(path)) return json({error: 'not_found'}, 404, {}, head);
      if (!env.ASSETS) return json({error: 'assets_not_configured'}, 503, {}, head);
      return await env.ASSETS.fetch(request);
    } catch (error) {
      // The reason goes to the Worker's log (wrangler tail), not to the visitor.
      console.error('storage_unavailable', request.method, base + path, String(error?.message || error));
      return json({error: 'storage_unavailable', message: 'The configured storage could not serve this request.'}, 503, {'Retry-After': '1'}, head);
    }
  },
};
