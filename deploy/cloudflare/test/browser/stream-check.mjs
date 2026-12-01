// How the player behaves while a clip loads and after it has loaded, in a real (headless) Chrome.
// usage: node stream-check.mjs <base-url> [--mbps N] [--rtt MS] [--port 9333] [--shots DIR]
//   --mbps / --rtt   limit the connection (Chrome's network emulation), to see what a slow line does
//   --shots DIR      save pictures of the page; leave it out for the blind-test data set, whose footage nobody may look at
// It checks the download strip, the move from the streamed copy to the in-memory copy (same frame before and
// after, also during playback), jump times before and after, and linked playback. Exit code 1 if a check fails.
import {connect} from './cdp.mjs';
import fs from 'node:fs';

const opt = (name, fallback) => { const i = process.argv.indexOf('--' + name); return i > 0 ? process.argv[i + 1] : fallback; };
const base = process.argv[2].replace(/\/$/, ''), mbps = Number(opt('mbps', 0)), rtt = Number(opt('rtt', 0)), port = Number(opt('port', 9333)), shots = opt('shots', '');
if (shots) fs.mkdirSync(shots, {recursive: true});
const J = v => JSON.stringify(v);
const results = [];
const check = (ok, name, detail = '') => { results.push({ok: !!ok, name}); console.log((ok ? 'PASS  ' : 'FAIL  ') + name + (detail ? '   ' + detail : '')); };
const median = a => { const s = a.filter(x => x >= 0).sort((x, y) => x - y); return s.length ? s[s.length >> 1] : -1; };

const p = await connect(port);
const media = [], errs = [];
p.on(m => {
  if (m.method === 'Network.requestWillBeSent' && /\/clips\//.test(m.params.request.url)) media.push(m.params.request.url.includes('whole=1') ? 'whole' : 'stream');
  if (m.method === 'Runtime.exceptionThrown') errs.push('exception: ' + (m.params.exceptionDetails.exception?.description || m.params.exceptionDetails.text));
  if (m.method === 'Runtime.consoleAPICalled' && m.params.type === 'error') errs.push('console.error: ' + m.params.args.map(a => a.value ?? a.description).join(' '));
});
const throttle = on => p.send('Network.emulateNetworkConditions', on && mbps
  ? {offline: false, latency: rtt, downloadThroughput: mbps * 1e6 / 8, uploadThroughput: 5e6 / 8}
  : {offline: false, latency: 0, downloadThroughput: -1, uploadThroughput: -1});
await p.send('Emulation.setDeviceMetricsOverride', {width: 1600, height: 1200, deviceScaleFactor: 1, mobile: false});
await p.nav('about:blank');
await throttle(true);
console.log(`${base}  ·  ${mbps ? mbps + ' Mbps, ' + rtt + ' ms delay' : 'connection not limited'}`);

// Jump the given player to several places, one after the other; returns the wait for each jump in ms (-1 = none within 20 s).
const jumps = (k, fractions) => p.evalJS(`(async () => { const P = __sg.players.${k}, out = [];
  for (const f of ${J(fractions)}) { const v = P.v, t = (Math.floor(f * (v.duration - 1) * ${60000 / 1001}) + 0.5) / ${60000 / 1001}, t0 = performance.now();
    out.push(await new Promise(res => { v.addEventListener('seeked', () => res(Math.round(performance.now() - t0)), {once: true}); v.currentTime = t; setTimeout(() => res(-1), 20000); }));
    await new Promise(r => setTimeout(r, 120)); }
  return out; })()`);
// A fingerprint of the picture a player shows (64 x 36 grey levels), to compare frames without anybody looking at them.
const picture = k => p.evalJS(`(() => { const v = __sg.players.${k}.v, c = document.createElement('canvas'); c.width = 64; c.height = 36;
  const g = c.getContext('2d', {willReadFrequently: true}); g.drawImage(v, 0, 0, 64, 36); const d = g.getImageData(0, 0, 64, 36).data, out = [];
  for (let i = 0; i < d.length; i += 4) out.push(Math.round((d[i] * 2 + d[i + 1] * 5 + d[i + 2]) / 8)); return out; })()`);
const differ = (a, b) => { let s = 0; for (let i = 0; i < a.length; i++) s += Math.abs(a[i] - b[i]); return s / a.length; };
const state = () => p.evalJS(`({A: {blob: __sg.players.A.onBlob, src: __sg.players.A.v.currentSrc.slice(0, 5), frame: __sg.players.A.frame(), paused: __sg.players.A.v.paused, strip: document.querySelector('#plA .ldTxt').textContent, cls: document.querySelector('#plA .ld').className, videos: document.querySelectorAll('#plA video').length},
  B: {blob: __sg.players.B.onBlob, src: __sg.players.B.v.currentSrc.slice(0, 5), frame: __sg.players.B.frame(), paused: __sg.players.B.v.paused, strip: document.querySelector('#plB .ldTxt').textContent, cls: document.querySelector('#plB .ld').className, videos: document.querySelectorAll('#plB video').length},
  clips: __sg.clips(), whole: __sg.whole()})`);

/* ---------- 1. whole-clip download switched off: plain streaming, with the buffer shown ---------- */
await p.nav(base + '/');
await p.evalJS(`localStorage.setItem('sg-whole-clip-v1', 'off')`);
await p.nav('about:blank'); await p.nav(base + '/');
check(await p.waitFor(`window.__sg && __sg.players.A.v.readyState >= 2 && __sg.players.B.v.readyState >= 2`, 60000), 'download off: both players show a frame');
let s = await state();
check(!s.whole && s.A.cls.includes('off') && /^Streaming/.test(s.A.strip) && s.clips.every(c => c.state === 'idle'), 'download off: strip says the clip is streamed, nothing is downloaded', J(s.A.strip));
check(await p.evalJS(`!document.querySelector('#plA .ld .btn').hidden && document.querySelector('#plA .ld .btn').textContent === 'Download whole clip'`), 'download off: the strip offers a "download the whole clip" button');
const streamJumps = await jumps('A', [0.5, 0.1, 0.8, 0.3, 0.95, 0.2, 0.65, 0.05, 0.75, 0.4]);
console.log(`      jump waits while streaming (ms): ${streamJumps.join(' ')}   median ${median(streamJumps)}`);
check(await p.evalJS(`document.querySelectorAll('#plA .scrub .buf').length >= 1`), 'download off: the timeline marks the buffered part');
if (shots) await p.shot(shots + '/01_streaming.png');

/* ---------- 2. whole-clip download on (the default) ---------- */
await p.evalJS(`localStorage.removeItem('sg-whole-clip-v1')`);
await p.nav('about:blank'); media.length = 0;
const t0 = Date.now();
await p.nav(base + '/');
check(await p.waitFor(`window.__sg && __sg.players.A.v.readyState >= 2 && __sg.players.B.v.readyState >= 2`, 60000), 'download on: both players show a frame', `${Date.now() - t0} ms after opening`);
const tFrame = Date.now() - t0;
s = await state();
check(s.whole, 'download on by default on a desktop-sized window');
// progress while it runs (on a fast line it may already be finished)
const seen = [];
for (let i = 0; i < 400; i++) {
  s = await state(); const c = s.clips.find(x => x.users.includes('A'));
  if (c && c.state === 'loading' && c.total) seen.push({pct: Math.round(100 * c.got / c.total), strip: s.A.strip});
  if (s.A.blob && s.B.blob) break;
  if (seen.length === 3 && shots && !fs.existsSync(shots + '/02_downloading.png')) await p.shot(shots + '/02_downloading.png');
  await p.sleep(mbps ? 500 : 60);
}
const tWhole = Date.now() - t0;
if (seen.length) {
  const texts = seen.filter(x => /^Downloading \d+% · [\d.]+ \/ [\d.]+ MB/.test(x.strip));   // the first reading may still say "connecting"
  check(seen.every((x, i) => !i || x.pct >= seen[i - 1].pct) && texts.length >= Math.max(1, seen.length - 2), 'download on: the strip counts up while the clip downloads',
    `${seen.length} readings, e.g. "${seen[Math.min(seen.length - 1, seen.length >> 1)].strip}"`);
} else console.log('      (the download finished before a progress reading could be taken)');
s = await state();
check(s.A.blob && s.B.blob && s.A.src === 'blob:' && s.B.src === 'blob:', 'both players moved onto the downloaded copy', `${(tWhole / 1000).toFixed(1)} s after opening; first frame after ${(tFrame / 1000).toFixed(1)} s`);
check(/^✓ Fully downloaded \([\d.]+ MB\)/.test(s.A.strip) && s.A.cls.includes('done') && s.B.cls.includes('done'), 'strip says the whole clip is here', J(s.A.strip));
check(s.A.videos === 1 && s.B.videos === 1, 'the streamed copies were removed (one video element per player)');
const sizes = s.clips.filter(c => c.state === 'done').map(c => (c.total / 1e6).toFixed(1) + ' MB');
console.log(`      clips in memory: ${sizes.join(', ')}; video requests so far: ${media.filter(x => x === 'whole').length} whole-file, ${media.filter(x => x === 'stream').length} streamed`);
const n0 = media.length;
const blobJumps = await jumps('A', [0.5, 0.1, 0.8, 0.3, 0.95, 0.2, 0.65, 0.05, 0.75, 0.4]);
console.log(`      jump waits after the download (ms): ${blobJumps.join(' ')}   median ${median(blobJumps)}`);
check(median(blobJumps) >= 0 && median(blobJumps) <= 150 && Math.max(...blobJumps) <= 400 && !blobJumps.includes(-1), 'after the download a jump takes well under half a second', `median ${median(blobJumps)} ms, longest ${Math.max(...blobJumps)} ms; while streaming: median ${median(streamJumps)} ms, longest ${Math.max(...streamJumps)} ms`);
check(media.length === n0, 'jumps after the download make no network request');
check(await p.evalJS(`(() => { const r = document.querySelector('#plA .scrub .buf'), bar = document.querySelector('#plA .scrub .bar'); return !!r && +r.getAttribute('width') > 0.97 * +bar.getAttribute('width'); })()`), 'the timeline shows the whole clip as available');
if (shots) await p.shot(shots + '/03_downloaded.png');

/* linked playback on the downloaded copies */
const linked = await p.evalJS(`(async () => { const A = __sg.players.A, B = __sg.players.B, c = {waitA: 0, waitB: 0, seekB: 0};
  A.v.addEventListener('waiting', () => c.waitA++); B.v.addEventListener('waiting', () => c.waitB++); B.v.addEventListener('seeking', () => c.seekB++);
  document.querySelector('#linkSeg button[data-m="pos"]').click(); A.el.dispatchEvent(new PointerEvent('pointerdown', {bubbles: true}));
  A.seekT(__sg.startOf(A.run) + 5); await new Promise(r => setTimeout(r, 800));
  const a0 = A.v.currentTime, b0 = B.v.currentTime, s0 = c.seekB, q0 = A.v.getVideoPlaybackQuality(); await A.v.play(); await new Promise(r => setTimeout(r, 10000));
  const adv = {a: A.v.currentTime - a0, b: B.v.currentTime - b0}, q1 = A.v.getVideoPlaybackQuality(); A.v.pause(); await new Promise(r => setTimeout(r, 400));
  document.querySelector('#linkSeg button[data-m="off"]').click();
  return {waitA: c.waitA, waitB: c.waitB, fixes: c.seekB - s0, advA: +adv.a.toFixed(2), advB: +adv.b.toFixed(2), frames: q1.totalVideoFrames - q0.totalVideoFrames, dropped: q1.droppedVideoFrames - q0.droppedVideoFrames}; })()`);
check(linked.waitA === 0 && linked.waitB === 0 && linked.advA > 9.5 && linked.fixes <= 2, 'linked playback for 10 s on the downloaded copies: no stall', J(linked));

/* ---------- 3. the move itself: same frame before and after ---------- */
// (a) paused: load another clip in A, park on a frame while it streams, and compare the picture after the move
const others = await p.evalJS(`Object.values(__sg.BY).map(r => r.bib).filter(b => b !== __sg.players.A.run.bib && b !== __sg.players.B.run.bib)`);
if (others.length < 2) console.log('      (fewer than two more clips published: the move is not tested separately)');
else {
  await throttle(false); await p.send('Network.emulateNetworkConditions', {offline: false, latency: 20, downloadThroughput: 25e6 / 8, uploadThroughput: 5e6 / 8});   // slow enough to act while it streams
  const r1 = await p.evalJS(`(async () => { const P = __sg.players.A, run = __sg.BY[${others[0]}]; P.load(run, __sg.startOf(run) + 20);
    const t0 = performance.now(); while (performance.now() - t0 < 30000 && !(P.v.readyState >= 2 && !P.v.seeking && Math.abs(P.T() - (__sg.startOf(run) + 20)) < 0.05)) await new Promise(r => setTimeout(r, 50));
    const st = () => __sg.clips().find(c => c.users.includes('A')).state;      // the whole-file download starts once the first frame is on screen
    while (performance.now() - t0 < 34000 && st() === 'idle') await new Promise(r => setTimeout(r, 30));
    return {blob: P.onBlob, frame: P.frame(), rs: P.v.readyState, state: st()}; })()`);
  await p.sleep(300);
  const before = await picture('A');
  check(!r1.blob && r1.state === 'loading' && r1.rs >= 2, 'another clip: picture appears while the whole file is still downloading', J(r1));
  const moved = await p.waitFor(`__sg.players.A.onBlob`, 120000, 100);
  await p.sleep(400);
  const after = await picture('A'), r2 = await p.evalJS(`({frame: __sg.players.A.frame(), videos: document.querySelectorAll('#plA video').length, paused: __sg.players.A.v.paused})`);
  check(moved && r2.frame === r1.frame && r2.videos === 1 && differ(before, after) < 2.5, 'paused: the move keeps the same frame and the same picture', `frame ${r1.frame} -> ${r2.frame}, picture difference ${differ(before, after).toFixed(2)} of 255`);
  // (b) playing: the clock must run on without a jump
  const r3 = await p.evalJS(`(async () => { const P = __sg.players.A, run = __sg.BY[${others[1]}]; P.load(run, __sg.startOf(run) + 10);
    const t0 = performance.now(); while (performance.now() - t0 < 30000 && !(P.v.readyState >= 2 && !P.v.seeking && Math.abs(P.T() - (__sg.startOf(run) + 10)) < 0.05)) await new Promise(r => setTimeout(r, 50));
    if (P.onBlob) return {early: true};
    await P.v.play(); const log = []; let moved = -1, last = P.v.currentTime, lastWall = performance.now(), worst = 0, back = 0;
    while (performance.now() - t0 < 120000) { await new Promise(r => requestAnimationFrame(r)); const t = P.v.currentTime, w = performance.now();
      if (moved < 0 && P.onBlob) moved = log.length; const dv = t - last, dw = (w - lastWall) / 1000; if (dv < -0.001) back = Math.max(back, -dv); worst = Math.max(worst, Math.abs(dv - dw)); log.push(+dv.toFixed(4)); last = t; lastWall = w;
      if (moved >= 0 && log.length - moved > 90) break; }
    const playing = !P.v.paused; P.v.pause();
    return {moved, playing, back: +back.toFixed(3), around: moved < 0 ? [] : log.slice(Math.max(0, moved - 3), moved + 6), videos: document.querySelectorAll('#plA video').length,
      stalls: log.filter(x => x === 0).length, frames: log.length}; })()`);
  if (r3.early) console.log('      (the clip finished downloading before playback could start: the move during playback is not tested)');
  else check(r3.moved >= 0 && r3.playing && r3.back <= 0.02 && Math.max(...r3.around.map(Math.abs)) < 0.12 && r3.videos === 1, 'playing: the move does not stop playback or jump back', J(r3));
  await throttle(true);
}

/* (c) the safety net: if the hidden second element never gets ready, the visible element is switched directly */
{
  const r5 = await p.evalJS(`(async () => { const P = __sg.players.B, e = P.clip, T = P.T(), sleep = ms => new Promise(r => setTimeout(r, ms));
    e.state = 'loading';                                             // (test only) so that the page does not move back while the streamed copy loads
    P.point(e.url, false, T);                                        // back onto the streamed copy; the clip itself stays in memory
    let t0 = performance.now(); while (performance.now() - t0 < 20000 && !(P.v.readyState >= 2 && !P.v.seeking && Math.abs(P.T() - T) < 0.02)) await sleep(50);
    const el = P.v, vw = el.parentNode, orig = vw.insertBefore.bind(vw), f0 = P.frame(), streamed = !P.onBlob && el.currentSrc.startsWith('http');
    vw.insertBefore = (n, ref) => { const r = orig(n, ref); if (n.tagName === 'VIDEO') { n.removeAttribute('src'); n.load(); } return r; };   // the second element gets no source
    e.state = 'done'; t0 = performance.now(); while (performance.now() - t0 < 12000 && !P.onBlob) await sleep(100);
    const ms = Math.round(performance.now() - t0); delete vw.insertBefore;
    t0 = performance.now(); while (performance.now() - t0 < 5000 && !(P.v.readyState >= 2 && !P.v.seeking)) await sleep(50);
    return {streamed, onBlob: P.onBlob, sameElement: P.v === el, frame0: f0, frame1: P.frame(), ms, videos: vw.querySelectorAll('video').length, src: P.v.currentSrc.slice(0, 5)}; })()`);
  check(r5.streamed && r5.onBlob && r5.sameElement && r5.frame1 === r5.frame0 && r5.videos === 1 && r5.src === 'blob:' && r5.ms > 4500 && r5.ms < 8000,
    'safety net: when the hidden second element never gets ready, the player switches directly after 5 s, on the same frame', J(r5));
}

/* ---------- 4. switching the download off and on again ---------- */
const r4 = await p.evalJS(`(async () => { const P = __sg.players.A, box = document.querySelector('#dlAll'); box.click(); const off = __sg.whole();
  const more = Object.values(__sg.BY).filter(r => !__sg.clips().some(c => c.clip === r.clip.split('/').pop() && c.state !== 'idle'));
  if (!more.length) { box.click(); return {skipped: true}; }
  P.load(more[0]); await new Promise(r => setTimeout(r, 1500)); const idle = __sg.clips().find(c => c.users.includes('A')).state, strip = document.querySelector('#plA .ldTxt').textContent;
  box.click(); await new Promise(r => setTimeout(r, 300)); return {off, idle, strip, on: __sg.whole(), now: __sg.clips().find(c => c.users.includes('A')).state}; })()`);
if (r4.skipped) console.log('      (every published clip is already in memory: the switch is not tested)');
else check(r4.off === false && r4.idle === 'idle' && /^Streaming/.test(r4.strip) && r4.on === true && /loading|done/.test(r4.now), 'the "whole clip" switch stops and restarts downloads', J(r4));

check(errs.length === 0, 'no console errors', errs.slice(0, 5).join(' | '));
const failed = results.filter(r => !r.ok);
console.log(`\n${results.length - failed.length}/${results.length} checks passed` + (failed.length ? '; FAILED: ' + failed.map(f => f.name).join('; ') : ''));
await throttle(false); p.close();
process.exit(failed.length ? 1 : 0);
