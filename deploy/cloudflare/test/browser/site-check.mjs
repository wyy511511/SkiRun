// End-to-end check of the read-only demo in a real (headless) Chrome.
// usage: node site-check.mjs <base-url> <out-dir> [debug-port] [--no-shots]   (needs Chrome started with --remote-debugging-port)
// <base-url> may point at a data set under a path, e.g. https://host/dh . --no-shots keeps the check from saving
// pictures of the page (used for the blind test, where nobody is supposed to look at the footage).
import {connect} from './cdp.mjs';
import fs from 'node:fs';

const base = process.argv[2].replace(/\/$/, ''), out = process.argv[3], port = Number(process.argv[4] || 9333), noShots = process.argv.includes('--no-shots');
fs.mkdirSync(out, {recursive: true});
const J = v => JSON.stringify(v);
const results = [];
const check = (ok, name, detail = '') => { results.push({ok: !!ok, name}); console.log((ok ? 'PASS  ' : 'FAIL  ') + name + (detail ? '   ' + detail : '')); };

/* ---------- 1. plain HTTP checks for every published clip ---------- */
const runsText = await (await fetch(base + '/data/runs.js')).text();
const SG = JSON.parse(runsText.replace(/^\s*window\.SG\s*=\s*/, '').replace(/;\s*$/, ''));
const bibs = SG.runs.map(r => r.bib);
console.log('published bibs: ' + bibs.join(', '));
let slowest = 0;
for (const r of SG.runs) {
  const url = base + '/' + r.clip;
  const head = await fetch(url, {method: 'HEAD'});
  const size = Number(head.headers.get('content-length'));
  const t0 = performance.now();
  const mid = Math.floor(size / 2);
  const part = await fetch(url, {headers: {Range: `bytes=${mid}-${mid + 2 * 1024 * 1024 - 1}`}});
  const buf = await part.arrayBuffer();
  const ms = performance.now() - t0; slowest = Math.max(slowest, ms);
  const ok = head.status === 200 && size > 1e6 && part.status === 206 && buf.byteLength === 2 * 1024 * 1024 &&
    part.headers.get('content-range') === `bytes ${mid}-${mid + 2 * 1024 * 1024 - 1}/${size}` && (part.headers.get('content-type') || '').startsWith('video/mp4');
  check(ok, `clip bib ${r.bib}: HEAD + 2 MB range from the middle`, `${(size / 1e6).toFixed(1)} MB, ${ms.toFixed(0)} ms`);
}
for (const [path, want] of [['/api/annotations', 200], ['/api/moments', 200], ['/api/capabilities', 200], ['/clips/sg_bib99.mp4', 404], ['/app/serve.py', 404]]) {      // bib 99 is not a published run
  const res = await fetch(base + path); check(res.status === want, `GET ${path} -> ${want}`, 'got ' + res.status);
}
const post = await fetch(base + '/api/annotations', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: '{}'});
check(post.status === 405, 'writes are refused (405)', 'got ' + post.status);

/* ---------- 2. browser ---------- */
const p = await connect(port);
const net = [], errs = [];
p.on(m => {
  if (m.method === 'Network.responseReceived') net.push({url: m.params.response.url, status: m.params.response.status, type: m.params.type});
  if (m.method === 'Runtime.exceptionThrown') errs.push('exception: ' + (m.params.exceptionDetails.exception?.description || m.params.exceptionDetails.text));
  if (m.method === 'Runtime.consoleAPICalled' && m.params.type === 'error') errs.push('console.error: ' + m.params.args.map(a => a.value ?? a.description).join(' '));
  if (m.method === 'Log.entryAdded' && m.params.entry.level === 'error') errs.push('log: ' + m.params.entry.text + ' ' + (m.params.entry.url || ''));
});
await p.send('Emulation.setDeviceMetricsOverride', {width: 1600, height: 1200, deviceScaleFactor: 1, mobile: false});
await p.nav('about:blank');
const tLoad = performance.now();
await p.nav(base + '/');
check(await p.waitFor(`window.__sg && __sg.players.A.v.readyState >= 2 && __sg.players.B.v.readyState >= 2`, 40000), 'page opens and both players show a frame', `${((performance.now() - tLoad) / 1000).toFixed(1)} s`);
await p.evalJS(`__sg.tour.close()`);      // the first-visit guide is checked separately below
const info = await p.evalJS(`({banner: document.querySelector('.ttl b').textContent.trim().slice(0, 60), cloud: document.body.classList.contains('cloud'), rows: document.querySelectorAll('#heads > *').length,
  save: document.querySelector('#saveState').textContent, A: __sg.players.A.run.bib, B: __sg.players.B.run.bib,
  durA: __sg.players.A.v.duration, durB: __sg.players.B.v.duration, marks: __sg.marks().length, ruler: document.querySelectorAll('#thumbs button').length})`);
console.log('page: ' + J(info));
// The page downloads each clip whole in the background and then moves the player onto that copy. Wait for it, so the
// checks below run on the state a visitor ends up in (stream-check.mjs covers the time before that, and the move itself).
const tWhole = performance.now();
const whole = await p.waitFor(`__sg.players.A.onBlob && __sg.players.B.onBlob`, 240000, 250);
check(whole, 'both clips download completely and the players move onto the downloaded copy',
  `${((performance.now() - tWhole) / 1000).toFixed(1)} s more; ` + await p.evalJS(`document.querySelector('#plA .ldTxt').textContent + ' | ' + document.querySelector('#plB .ldTxt').textContent`));
check(info.banner.length > 5 && !/[\u4e00-\u9fff]/.test(await p.evalJS(`document.body.innerText`)), 'page has a title and no untranslated text', info.banner);
check(info.cloud === true, 'the page knows it is on the read-only site (corrections stay in the browser)', info.save);
check(info.rows >= bibs.length, 'timeline has one row per racer', info.rows + ' rows');
if (!noShots) await p.shot(out + '/01_home.png');

const seek = (k, Tv) => p.evalJS(`new Promise(res => { const P = __sg.players.${k}, v = P.v, t0 = performance.now();
  const done = () => res({T: P.T(), ms: Math.round(performance.now() - t0), rs: v.readyState});
  v.addEventListener('seeked', done, {once: true}); P.seekT(${Tv}); setTimeout(() => res({timeout: true, rs: v.readyState}), 15000); })`);
const startA = await p.evalJS(`__sg.startOf(__sg.players.A.run)`), fps = 60000 / 1001;
for (const dt of [30, 5, 55]) {
  const s = await seek('A', startA + dt);
  check(!s.timeout && Math.abs(s.T - (startA + dt)) <= 1.01 / fps, `player A: jump to start + ${dt} s lands on the right frame`, J(s));
}
const play = await p.evalJS(`(async () => { const v = __sg.players.A.v; v.muted = true; const t0 = v.currentTime; await v.play(); await new Promise(r => setTimeout(r, 3000)); v.pause(); return {adv: +(v.currentTime - t0).toFixed(3)}; })()`);
check(play.adv > 2.4 && play.adv < 3.4, 'player A: plays in real time for 3 s', J(play));
const step = await p.evalJS(`(async () => { const P = __sg.players.A, w = () => new Promise(r => P.v.addEventListener('seeked', r, {once: true}));
  const f0 = P.frame(); let q = w(); P.step(1); await q; const f1 = P.frame(); q = w(); P.step(-1); await q; return {f0, f1, f2: P.frame()}; })()`);
check(step.f1 === step.f0 + 1 && step.f2 === step.f0, 'player A: single-frame step forward and back', J(step));

/* linked players: same course position, then same elapsed time */
// The expected position is recomputed here from the published landmark data, independently of the page's own code.
const model = await p.evalJS(`({a: __sg.players.A.run.bib, b: __sg.players.B.run.bib, sa: __sg.startOf(__sg.players.A.run), sb: __sg.startOf(__sg.players.B.run),
  marks: __sg.marks().filter(k => k.kind === 'auto').map(k => ({pos: k.pos, hits: k.hits}))})`);
const cmap = (bib, start) => { const pts = [[0, start]]; model.marks.forEach(k => { const h = k.hits[bib], q = pts[pts.length - 1];
  if (h && (h.cls === 'ok' || h.cls === 'src') && k.pos > q[0] + 0.05 && h.t > q[1] + 0.05) pts.push([k.pos, h.t]); }); return pts; };
const lerp = (x, pts, i, j) => { const n = pts.length; if (x <= pts[0][i]) return pts[0][j] + (x - pts[0][i]); if (x >= pts[n - 1][i]) return pts[n - 1][j] + (x - pts[n - 1][i]);
  let lo = 0; while (lo < n - 2 && pts[lo + 1][i] <= x) lo++; const f = (x - pts[lo][i]) / (pts[lo + 1][i] - pts[lo][i]); return pts[lo][j] + f * (pts[lo + 1][j] - pts[lo][j]); };
const mapA = cmap(model.a, model.sa), mapB = cmap(model.b, model.sb);
for (const mode of ['pos', 'time']) {
  await p.evalJS(`document.querySelector('#linkSeg button[data-m="${mode}"]').click()`);
  let worst = 0, detail = [];
  for (const dt of [12, 33, 51]) {
    const r = await p.evalJS(`(async () => { const A = __sg.players.A, B = __sg.players.B; A.el.dispatchEvent(new PointerEvent('pointerdown', {bubbles: true}));
      const w = new Promise(r => B.v.addEventListener('seeked', r, {once: true})); A.seekT(${model.sa + dt}); A.step(0);
      await Promise.race([w, new Promise(r => setTimeout(r, 8000))]); await new Promise(r => setTimeout(r, 400));
      return {TA: A.T(), TB: B.T(), state: __sg.state().link}; })()`);
    const want = mode === 'pos' ? lerp(lerp(r.TA, mapA, 1, 0), mapB, 0, 1) : model.sb + (r.TA - model.sa);
    worst = Math.max(worst, Math.abs(r.TB - want)); detail.push(`A +${(r.TA - model.sa).toFixed(2)} s -> B +${(r.TB - model.sb).toFixed(2)} s`);
    if (r.state !== mode) worst = 99;
  }
  check(worst <= 2.1 / fps, `linked players (${mode === 'pos' ? 'same course position' : 'same elapsed time'}): B follows A`, detail.join('; ') + `; worst error ${(worst * 1000).toFixed(0)} ms`);
}
await p.evalJS(`document.querySelector('#linkSeg button[data-m="off"]').click()`);
if (!noShots) await p.shot(out + '/02_linked.png');

/* every racer loads in player A */
for (const bib of bibs) {
  const r = await p.evalJS(`(async () => { const P = __sg.players.A, run = __sg.BY[${bib}]; P.load(run, __sg.startOf(run) + 20);
    const t0 = performance.now(); while (performance.now() - t0 < 20000) { if (P.run === run && P.v.readyState >= 2 && !P.v.seeking && Math.abs(P.T() - (__sg.startOf(run) + 20)) < 0.05) break; await new Promise(r => setTimeout(r, 100)); }
    return {rs: P.v.readyState, err: P.v.error && P.v.error.code, off: +(P.T() - __sg.startOf(run)).toFixed(3), ms: Math.round(performance.now() - t0), src: P.v.currentSrc.split('/').pop()}; })()`);
  check(r.rs >= 2 && !r.err && Math.abs(r.off - 20) < 0.05, `racer ${bib} loads and seeks in player A`, J(r));
}
if (!noShots) await p.shot(out + '/03_last_racer.png');

/* every ruler item: open the detail panel and make sure all pictures arrive */
const n = await p.evalJS(`document.querySelectorAll('#thumbs button').length`);
let badImgs = [];
for (let i = 0; i < n; i++) {
  const r = await p.evalJS(`(async () => { const b = document.querySelectorAll('#thumbs button')[${i}]; const label = b.textContent.trim(); b.click();
    await new Promise(r => setTimeout(r, 150)); const imgs = [...document.querySelectorAll('#detail img, #thumbs img')]; imgs.forEach(im => { im.loading = 'eager'; });
    const t0 = performance.now(); while (performance.now() - t0 < 15000 && imgs.some(im => !im.complete)) await new Promise(r => setTimeout(r, 100));
    return {label, cards: document.querySelectorAll('#detail .card').length, bad: imgs.filter(im => !(im.complete && im.naturalWidth > 0)).map(im => im.src.split('/').pop())}; })()`);
  if (r.bad.length) badImgs.push(r.label + ': ' + r.bad.join(' '));
  if (i === 2) if (!noShots) await p.shot(out + '/04_detail.png');
}
check(badImgs.length === 0, `all pictures load for all ${n} ruler items`, badImgs.slice(0, 6).join(' | '));

/* research memo page */
await p.nav(new URL('/findings.html', base + '/').href);
const memo = await p.evalJS(`({title: document.title, chars: document.body.innerText.length, path: location.pathname})`);
check(memo.chars > 2000, 'research memo page opens', J(memo));
if (!noShots) await p.shot(out + '/05_memo.png');

/* network + console summary */
const by = {};
net.forEach(x => { const path = new URL(x.url).pathname; const kind = path.startsWith('/api/frame') ? 'thumbnail' : path.startsWith('/clips/') ? 'video' : path.startsWith('/api/') ? 'api' : 'page'; const k = kind + ' ' + x.status; by[k] = (by[k] || 0) + 1; });
console.log('responses: ' + J(by));
const bad = net.filter(x => x.status >= 400);
check(bad.length === 0, 'no failed requests', bad.slice(0, 8).map(x => x.status + ' ' + new URL(x.url).pathname + new URL(x.url).search).join(' | '));
check(errs.length === 0, 'no console errors', errs.slice(0, 6).join(' | '));
const failed = results.filter(r => !r.ok);
console.log(`\n${results.length - failed.length}/${results.length} checks passed` + (failed.length ? '; FAILED: ' + failed.map(f => f.name).join('; ') : ''));
p.close();
process.exit(failed.length ? 1 : 0);
