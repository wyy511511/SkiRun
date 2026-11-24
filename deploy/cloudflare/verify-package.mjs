/** Read-only integration check against actual packaged assets and media.
 * No network, listening port, credentials, writes, or whole-video buffering.
 */
import assert from 'node:assert/strict';
import {readFile, stat, open} from 'node:fs/promises';
import {createReadStream} from 'node:fs';
import {Readable} from 'node:stream';
import {Script} from 'node:vm';
import {fileURLToPath} from 'node:url';
import path from 'node:path';
import worker from './src/worker.mjs';

const base = path.dirname(fileURLToPath(import.meta.url));
const root = path.resolve(base, '../..');
const generated = path.join(base, '.generated');
const publicDir = path.join(generated, 'public');
const manifest = JSON.parse(await readFile(path.join(generated, 'manifest.json'), 'utf8'));
assert.equal(manifest.complete, true, 'Package must be complete');
assert.equal(manifest.mode, 'read-only');
const objects = new Map();
for (const record of manifest.objects) {
  assert.ok(!objects.has(record.key), `Duplicate media key ${record.key}`);
  const file = path.resolve(root, record.file);
  assert.ok(file.startsWith(root + path.sep), 'Media must remain inside the workspace');
  const info = await stat(file);
  assert.ok(info.isFile() && info.size > 0, `Missing/empty media ${record.file}`);
  assert.equal(info.size, record.size, `Media size changed ${record.key}`);
  objects.set(record.key, {...record, file, uploaded: info.mtime, httpEtag: `"local-${info.size}-${Math.floor(info.mtimeMs)}"`});
}

async function parseData(name, global) {
  const source = await readFile(path.join(publicDir, 'data', name), 'utf8');
  new Script(source, {filename: name});
  const prefix = `window.${global}`;
  assert.ok(source.trim().startsWith(prefix));
  return JSON.parse(source.slice(source.indexOf('=') + 1).trim().replace(/;$/, ''));
}
const SG = await parseData('runs.js', 'SG');
const LM = await parseData('landmarks.js', 'SG_LM');
const SV = await parseData('start_views.js', 'SG_SV');
const annotations = JSON.parse(await readFile(path.join(publicDir, 'data/initial-annotations.json'), 'utf8'));
const moments = JSON.parse(await readFile(path.join(publicDir, 'data/initial-moments.json'), 'utf8'));
assert.deepEqual(SG.runs.map(r => r.bib).sort((a,b) => a-b), [...manifest.bibs].sort((a,b) => a-b));
assert.ok(SG.runs.some(r => r.bib === SG.ref.bib), 'Selected runs must contain the reference');
let inlineScripts = 0;
for (const page of ['index.html', 'findings.html']) {
  const html = await readFile(path.join(publicDir, page), 'utf8');
  for (const match of html.matchAll(/<script\b([^>]*)>([\s\S]*?)<\/script>/gi)) {
    const src = /\bsrc\s*=\s*["']([^"']+)["']/i.exec(match[1]);
    if (src) {
      assert.ok(!/^(?:https?:)?\/\//.test(src[1]), 'Demo scripts must be packaged locally');
      const source = await readFile(path.join(publicDir, src[1]), 'utf8');
      new Script(source, {filename: src[1]});
    } else if (!/\btype\s*=\s*["']application\/(?:ld\+)?json/.test(match[1])) {
      new Script(match[2], {filename: `${page}:inline-${++inlineScripts}`});
    }
  }
  if (page === 'index.html') assert.match(html, /只读演示/);
}

let mediaGets = 0;
const metadata = object => ({...object, writeHttpMetadata(headers) {headers.set('Content-Type', object.content_type);}});
const env = {
  ASSETS: {async fetch(req) {
    const pathname = new URL(req.url).pathname;
    const file = path.resolve(publicDir, '.' + (pathname === '/' ? '/index.html' : pathname));
    if (!file.startsWith(publicDir + path.sep)) return new Response(null, {status: 404});
    try {
      const data = await readFile(file);
      return new Response(req.method === 'HEAD' ? null : data, {headers: {'Content-Length': String(data.length)}});
    } catch {return new Response(null, {status: 404});}
  }},
  MEDIA: {
    async head(key) {const object = objects.get(key); return object ? metadata(object) : null;},
    async get(key, options = {}) {
      const object = objects.get(key); if (!object) return null;
      mediaGets++;
      const range = options.range;
      const start = range?.offset ?? 0, end = range ? start + range.length - 1 : object.size - 1;
      return {...metadata(object), ...(range ? {range} : {}),
        body: Readable.toWeb(createReadStream(object.file, {start, end})),
        arrayBuffer() {throw new Error('Whole media buffering is forbidden');}};
    },
  },
};
const fetchLocal = (pathname, method = 'GET', headers = {}) => worker.fetch(new Request('https://local.invalid' + pathname, {method, headers}), env);
async function readPart(file, offset, length) {
  const handle = await open(file, 'r');
  try {const buffer = Buffer.alloc(length); const {bytesRead} = await handle.read(buffer, 0, length, offset); return buffer.subarray(0, bytesRead);}
  finally {await handle.close();}
}

for (const pathname of ['/', '/findings.html', '/robots.txt', '/data/runs.js', '/data/landmarks.js', '/data/start_views.js'])
  assert.equal((await fetchLocal(pathname)).status, 200, `Static route ${pathname}`);
assert.deepEqual(await (await fetchLocal('/api/annotations')).json(), annotations);
assert.deepEqual(await (await fetchLocal('/api/moments')).json(), moments);
const caps = await (await fetchLocal('/api/capabilities')).json();
assert.equal(caps.mode, 'read-only'); assert.equal(caps.alignment.available, false);
for (const endpoint of ['/api/annotations', '/api/moments']) assert.equal((await fetchLocal(endpoint, 'POST')).status, 405);

let videoRanges = 0;
for (const run of SG.runs) {
  const object = objects.get(run.clip); assert.ok(object, `Selected clip missing: ${run.clip}`);
  const before = mediaGets;
  const head = await fetchLocal('/' + run.clip, 'HEAD', {Range: 'bytes=0-9'});
  assert.equal(head.status, 200); assert.equal(+head.headers.get('Content-Length'), object.size);
  assert.equal(await head.text(), ''); assert.equal(mediaGets, before, 'HEAD must not read a media body');
  for (const [range, offset, length] of [['bytes=0-4095', 0, 4096], ['bytes=-1024', object.size - 1024, 1024]]) {
    const res = await fetchLocal('/' + run.clip, 'GET', {Range: range});
    assert.equal(res.status, 206); assert.equal(res.headers.get('Content-Type'), 'video/mp4');
    assert.equal(res.headers.get('Content-Range'), `bytes ${offset}-${offset + length - 1}/${object.size}`);
    assert.deepEqual(Buffer.from(await res.arrayBuffer()), await readPart(object.file, offset, length));
    videoRanges++;
  }
  assert.equal((await fetchLocal('/' + run.clip, 'GET', {Range: `bytes=${object.size}-`})).status, 416);
}

// Derive the actual frontend requests, including its millisecond rounding, from the published data.
const expectedFrames = new Map(), fps = 60000 / 1001;
function expectFrame(bib, timestamp, width) {
  const run = SG.runs.find(r => r.bib === +bib); assert.ok(run, `Frame references unpublished bib ${bib}`);
  const t = Number(timestamp.toFixed(3)), k = Math.floor((t - run.clip_start) * fps + 1e-6);
  const key = `thumbs/b${String(bib).padStart(2, '0')}_${k}_${width}.jpg`;
  expectedFrames.set(key, `/api/frame?bib=${bib}&t=${t.toFixed(3)}&w=${width}`);
}
for (const item of LM.landmarks) {
  for (const width of [160, 480]) expectFrame(item.src_bib, item.t_src, width);
  for (const [bib, hit] of Object.entries(item.hits)) expectFrame(bib, hit.t, 240);
}
for (const item of moments.moments) {
  for (const width of [160, 480]) expectFrame(item.bib, item.t, width);
  for (const [bib, hit] of Object.entries(item.hits || {})) expectFrame(bib, hit.t, 240);
}
for (const run of SG.runs) {
  let start = run.rel === 'weak' && LM.starts?.[run.bib] ? LM.starts[run.bib].t : run.push;
  if (annotations.starts?.[run.bib]?.status === 'corrected') start = annotations.starts[run.bib].start;
  const replay = SV.views?.[run.bib] === 'replay' && SV.replay_shown?.[run.bib];
  expectFrame(run.bib, (replay || start) - 0.15, 240);
}
assert.equal(expectedFrames.size, manifest.thumbnail_count, 'All expected thumbnail requests must be in the package');
for (const [key, pathname] of expectedFrames) {
  const object = objects.get(key); assert.ok(object, `Missing expected thumbnail ${key}`);
  const res = await fetchLocal(pathname); assert.equal(res.status, 200, `${pathname} -> ${key}`);
  assert.equal(res.headers.get('Content-Type'), 'image/jpeg');
  const data = Buffer.from(await res.arrayBuffer());
  assert.equal(data.length, object.size); assert.equal(data[0], 0xff); assert.equal(data[1], 0xd8);
  assert.deepEqual(data, await readFile(object.file), `Thumbnail routing mismatch ${key}`);
}
const rejectedBib = Array.from({length: 99}, (_, i) => i + 1).find(b => !manifest.bibs.includes(b));
assert.equal((await fetchLocal(`/clips/sg_bib${String(rejectedBib).padStart(2, '0')}.mp4`)).status, 404);
assert.equal((await fetchLocal(`/api/frame?bib=${rejectedBib}&t=100&w=240`)).status, 404);

console.log(JSON.stringify({ok: true, mode: manifest.mode, bibs: manifest.bibs, mediaObjects: objects.size,
  mediaBytes: manifest.media_bytes, inlineScriptsCompiled: inlineScripts, videoRangesVerified: videoRanges,
  thumbnailsVerified: expectedFrames.size, apiSnapshotsVerified: 2, networkUsed: false,
  limitation: 'Local ASSETS/R2 integration only; deployed Cloudflare playback is not verified.'}, null, 2));
