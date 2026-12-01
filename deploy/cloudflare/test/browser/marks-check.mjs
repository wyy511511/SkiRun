// Landmarks by hand and the guide, on the hosted read-only site, in a real (headless) Chrome:
// the nine guide steps (step 5 clicks a landmark and both videos jump to it), add a landmark from the frame on screen,
// see it on every athlete's track, set it for the second athlete (the gap there becomes the exact one), open an athlete
// at the selected landmark from the list, reload (kept in this browser), correct an automatic landmark and take the
// correction back, delete the landmark, and a video that fails to load is retried.
// usage: node marks-check.mjs <page-url> [shots-dir | noshots] [debug-port]      e.g. https://host/downhill/ noshots
import {connect} from './cdp.mjs';
const base = process.argv[2], shots = process.argv[3] && process.argv[3] !== 'noshots' ? process.argv[3] : '';
const p = await connect(Number(process.argv[4] || 9333)); const errs = []; let bad = 0;
p.on(m => { if (m.method === 'Runtime.exceptionThrown') errs.push(m.params.exceptionDetails.exception?.description || m.params.exceptionDetails.text);
  if (m.method === 'Runtime.consoleAPICalled' && m.params.type === 'error') errs.push(m.params.args.map(a => a.value ?? a.description).join(' ')); });
const check = (name, ok, detail) => { if (!ok) bad++; console.log((ok ? 'ok    ' : 'FAIL  ') + name + (detail === undefined ? '' : ' | ' + (typeof detail === 'string' ? detail : JSON.stringify(detail)))); };
await p.send('Emulation.setDeviceMetricsOverride', {width: 1500, height: 1000, deviceScaleFactor: 1, mobile: false});
await p.send('Emulation.setEmulatedMedia', {features: [{name: 'prefers-reduced-motion', value: 'no-preference'}]});      // so that the guide's pointer glides, whatever this machine is set to
const ready = () => p.waitFor(`window.__sg && __sg.players.A.v.readyState >= 2 && __sg.players.B.v.readyState >= 2`, 60000);
const open = async () => { await p.nav('about:blank'); await p.nav(base); return ready(); };
const PRE = `const nap = ms => new Promise(r => setTimeout(r, ms)), A = __sg.players.A, B = __sg.players.B, mark = id => __sg.marks().find(x => x.id === id),
  btn = (sel, txt) => [...document.querySelectorAll(sel)].find(b => b.textContent.includes(txt)),
  go = async (P, T) => { P.el.dispatchEvent(new PointerEvent('pointerdown', {bubbles: true})); P.v.pause(); const w = new Promise(r => P.v.addEventListener('seeked', r, {once: true})); P.seekT(T); await Promise.race([w, nap(8000)]); await nap(500); };`;
const run = body => p.evalJS(`(async () => { ${PRE} ${body} })()`);

await open();
await p.evalJS(`['my-landmarks-v1:' + location.pathname.replace(/[^/]*$/, ''), 'guide-seen-v3', 'sg-whole-clip-v1'].forEach(k => localStorage.removeItem(k))`);
check('page ready', await open());

// ---- the guide ----
check('the guide opens on a first visit', await p.evalJS(`!document.querySelector('#tour').hidden`));
const steps = await p.evalJS(`__sg.tour.steps`); check('the guide has eleven steps', steps === 11, steps);
for (let i = 0; i < steps; i++) {
  await p.evalJS(`__sg.tour.show(${i})`);
  if (i === 6) { await p.sleep(1750); if (shots) await p.shot(`${shots}/guide_5_pointer.png`); await p.sleep(2600); }     // the pointer glides to the landmark, clicks, the panel opens
  else await p.sleep(i === 7 ? 5200 : 500);
  const r = await p.evalJS(`(() => { const q = s => document.querySelector(s).getBoundingClientRect().toJSON(), h = q('#tourHole'), c = q('#tourCard'), m = q('#monitors'),
      inside = (a, b) => a.left >= b.left - 2 && a.right <= b.right + 2 && a.top >= b.top - 2 && a.bottom <= b.bottom + 2;
    return {t: document.querySelector('#tourTitle').textContent, none: document.querySelector('#tourHole').classList.contains('none'), hole: [h.left, h.top, h.width, h.height].map(Math.round), card: [c.left, c.top, c.width, c.height].map(Math.round),
      onScreen: c.left >= 0 && c.top >= 0 && c.right <= innerWidth + 1 && c.bottom <= innerHeight + 1, overMonitors: Math.abs(h.width - m.width) < 30 && h.height > m.height * 0.8, belowMonitors: h.top >= m.bottom - 12,
      tags: ['A', 'B'].map(k => { const t = document.querySelector('#tourTag' + k); return t.hidden ? null : {text: t.textContent, onVideo: inside(t.getBoundingClientRect(), q('#pl' + k + ' .vwrap'))}; }),
      pointerHidden: document.querySelector('#tourCur').hidden, focus: __sg.tour.focus()}; })()`);
  check(`step ${i} lights up a part of the page, card on screen`, !r.none && r.hole[2] > 20 && r.onScreen, `${r.t} | hole ${r.hole.join(',')} | card ${r.card.join(',')}`);
  if (i === 0) check('the first step lights up both videos and labels them: left = your athlete, right = the fastest run', r.overMonitors && !!r.tags[0] && !!r.tags[1] && r.tags[0].onVideo && r.tags[1].onVideo && /LEFT/.test(r.tags[0].text) && /RIGHT.*fastest/.test(r.tags[1].text), r.tags);
  if (i === 1) check('the labels on the videos are shown on the first step only', r.tags[0] === null && r.tags[1] === null);
  if (i === 6) {
    const st = await run(`const s = __sg.state(), k = mark(s.selId); return {sel: s.selId, inText: !!k && document.querySelector('#tourBody').innerText.includes(k.id), ring: document.querySelectorAll('#thumbs .th.sel').length,
      panel: !document.querySelector('#detail').hidden && (document.querySelector('#detail h3') || {}).textContent, cards: document.querySelectorAll('#detail .card').length};`);
    check('step 6: the guide\'s pointer clicks a landmark, and the light moves to its panel', !!st.sel && st.inText && st.ring === 1 && !!st.panel && st.cards > 0 && r.focus === '#detail' && r.belowMonitors && r.pointerHidden, {...st, focus: r.focus});
  }
  if (i === 7) {
    const st = await run(`const s = __sg.state(), k = mark(s.selId); return {sel: s.selId, link: s.link, dA: k ? +(A.T() - k.hits[A.run.bib].t).toFixed(3) : null, dB: k ? +(B.T() - k.hits[B.run.bib].t).toFixed(3) : null};`);
    check('step 7: the pointer clicks an athlete in the panel, both videos are at the landmark and lit up', !!st.sel && Math.abs(st.dA) < 0.03 && Math.abs(st.dB) < 0.03 && st.link === 'pos' && r.focus === '#monitors' && r.overMonitors && r.pointerHidden, {...st, focus: r.focus});
  }
  if (shots) await p.shot(`${shots}/guide_${i}.png`);
}
await p.evalJS(`__sg.tour.close()`);

// ---- the landmark panel: green and orange bottoms, and a line that says what a click does ----
const cards = await run(`const k = mark(__sg.state().selId), bg = c => c ? getComputedStyle(c.querySelector('div:last-child')).backgroundColor : null, lbl = document.querySelector('#thumbs .th.c-hi span');
  return {id: k && k.id, nOk: k && k.nOk, nMaybe: k && k.nMaybe, ok: document.querySelectorAll('#detail .card.q-ok').length, unsure: document.querySelectorAll('#detail .card.q-maybe').length,
    bgOk: bg(document.querySelector('#detail .card.q-ok')), bgUnsure: bg(document.querySelector('#detail .card.q-maybe')), how: (document.querySelector('#detail .howto') || {}).textContent || '',
    hint: (document.querySelector('#detail .card') || {dataset: {}}).dataset.hint, tag: (document.querySelector('#detail .covTag') || {}).textContent, label: lbl ? getComputedStyle(lbl).backgroundColor : null, scrollTop: document.querySelector('.lower').scrollTop};`);
check('in the landmark panel reliable matches have a green bottom and unsure ones an orange bottom', !!cards.id && cards.ok === cards.nOk && cards.unsure === cards.nMaybe && !!cards.bgOk && cards.bgOk !== 'rgba(0, 0, 0, 0)' && (cards.unsure === 0 || (!!cards.bgUnsure && cards.bgUnsure !== cards.bgOk)),
  {id: cards.id, ok: cards.ok, unsure: cards.unsure, bgOk: cards.bgOk, bgUnsure: cards.bgUnsure});
check('the panel says what a click on an athlete does, and the pictures\' labels are coloured', /Move the pointer to an athlete and click/.test(cards.how) && /Open on the left/.test(cards.hint || '') && /found in/.test(cards.tag || '') && !!cards.label && cards.label !== 'rgba(0, 0, 0, 0)' && cards.scrollTop === 0,
  {hint: cards.hint, tag: cards.tag, label: cards.label});

// ---- the gap chart ----
const num = t => { const m = /([+−±])(\d+\.\d+)/.exec(t || ''); return m ? (m[1] === '−' ? -1 : 1) * +m[2] : null; };      // "+0.42 s" -> 0.42
const chart = await run(`await go(A, __sg.startOf(A.run) + 20); const g = __sg.gap(), svg = document.querySelector('#gapChart svg'), q = svg.getBoundingClientRect();
  const curX = () => +svg.querySelector('.cur').getAttribute('x1'), x1 = curX(), label = svg.querySelector('.curTxt').textContent, readout = (document.querySelector('#plA .ov .g') || {}).textContent || '';
  const fin = g.offs.find(o => o.n === 'Fin'), secs = [...svg.querySelectorAll('.sec')].length, dots = svg.querySelectorAll('.off').length;
  // a click at 60 % of the chart's width: both videos go to that place
  const X = q.left + 58 + (q.width - 70) * 0.6, opt = {bubbles: true, clientX: X, clientY: q.top + 30, pointerId: 1};
  svg.dispatchEvent(new PointerEvent('pointerdown', opt)); svg.dispatchEvent(new PointerEvent('pointerup', opt)); await nap(1500);
  const want = 0.6 * g.xmax, x2 = curX();
  return {a: g.a, b: g.b, bibs: [A.run.bib, B.run.bib], n: g.n, lines: svg.querySelectorAll('.ln').length, colours: ['gain', 'lose', 'same'].map(c => svg.querySelectorAll('.ln.' + c).length), band: svg.querySelectorAll('.band').length,
    dots, secs, splits: g.offs.map(o => o.n), finGap: fin ? +fin.g.toFixed(2) : null, official: A.run.official && B.run.official ? +(A.run.official - B.run.official).toFixed(2) : null,
    label, readout, x1: Math.round(x1), x2: Math.round(x2), wantX: Math.round(58 + (q.width - 70) * 0.6), title: document.querySelector('#gapTitle').textContent, note: document.querySelector('#gapNote').textContent,
    elapsedA: +(A.T() - __sg.startOf(A.run)).toFixed(2), elapsedB: +(B.T() - __sg.startOf(B.run)).toFixed(2), wantPos: +want.toFixed(2)};`);
check('the gap chart shows the two athletes on screen, with a line, a band, and stretches coloured by gaining or losing', chart.a === chart.bibs[0] && chart.b === chart.bibs[1] && chart.lines >= 2 && chart.lines === chart.n && chart.band === 1 && chart.colours[0] + chart.colours[1] > 0 && /wins or loses time/.test(chart.title),
  {pair: chart.bibs, landmarks: chart.n, gainLoseSame: chart.colours, title: chart.title});
check('it carries the official intermediate times: one dot and one section each, ending at the official finish gap', chart.dots === chart.splits.length && chart.secs === chart.splits.length && (chart.splits.length === 0 || (chart.finGap !== null && chart.finGap === chart.official)) && /official/.test(chart.note),
  {splits: chart.splits, finGap: chart.finGap, official: chart.official});
check('the marker shows the same gap as the corner of the video, and a click in the chart moves both videos there', num(chart.label) !== null && num(chart.readout) !== null && Math.abs(num(chart.label) - num(chart.readout)) <= 0.051 && Math.abs(chart.x2 - chart.wantX) <= 3 && Math.abs(chart.x2 - chart.x1) > 20,
  {label: chart.label, readout: chart.readout, markerBefore: chart.x1, markerAfter: chart.x2, clickedAt: chart.wantX, elapsedA: chart.elapsedA, elapsedB: chart.elapsedB});

// ---- grey "?" help boxes ----
const help = await run(`const pop = document.querySelector('#pop'); document.querySelector('#plA .startRow .q').click(); await nap(150);
  const a = {open: !pop.hidden, title: (pop.querySelector('h4') || {}).textContent, labels: [...pop.querySelectorAll('li .chip')].map(c => c.textContent), now: (pop.querySelector('li.now .chip') || {}).textContent, chip: document.querySelector('#plA .startRow .chip').textContent};
  document.body.dispatchEvent(new PointerEvent('pointerdown', {bubbles: true})); await nap(100); const closed = pop.hidden;
  document.querySelector('#plA .plHead .q').click(); await nap(150); const b = {open: !pop.hidden, title: (pop.querySelector('h4') || {}).textContent, ways: pop.querySelectorAll('li').length, text: pop.innerText};
  document.querySelector('.rulerL .q').click(); await nap(150); const c = {open: !pop.hidden, title: (pop.querySelector('h4') || {}).textContent};
  document.body.dispatchEvent(new KeyboardEvent('keydown', {key: 'Escape', bubbles: true})); await nap(100);
  return {a, closed, b, c, closedByEscape: pop.hidden};`);
check('the "?" next to a start label explains the labels and marks the current one', help.a.open && /start time/.test(help.a.title || '') && help.a.labels.includes('set by you') && help.a.now === help.a.chip && help.closed, help.a);
check('the "?" next to an athlete menu lists four ways to choose, among them the landmark panel and the timeline', help.b.open && help.b.ways === 4 && /landmark picture/.test(help.b.text) && /dot on an athlete/.test(help.b.text) && help.c.open && /start time/.test(help.c.title || '') && help.closedByEscape,
  {ways: help.b.ways, title: help.b.title, listHeader: help.c.title});

// ---- add a landmark ----
const add = await run(`await go(A, __sg.startOf(A.run) + 31.2); const T = A.T(); btn('#plA .row button', 'Add landmark').click(); await nap(150);
  document.querySelector('#plA .pick input').value = 'Test place'; btn('#plA .pick button', 'Save').click(); await nap(700);
  const m = __sg.myMarks(), u = m.added[0], k = u && mark(u.id), hb = btn('#plB .row button', 'here'), ha = btn('#plA .row button', 'here');
  return {T, n: m.added.length, id: u && u.id, t: u && u.t, img: u ? u.img.length : 0, sel: __sg.state().selId, thumb: document.querySelectorAll('#thumbs .th.mine').length,
    thumbPx: (document.querySelector('#thumbs .th.mine img') || {}).naturalWidth || 0, athletes: Object.keys(__sg.BY).length, onTracks: k ? Object.keys(k.hits).length : 0, byHand: k ? k.nYou : 0,
    solid: document.querySelectorAll('#tracks .mo.sel.you').length, hollow: document.querySelectorAll('#tracks .mo.sel.maybe').length, save: document.querySelector('#saveState').textContent,
    hereB: hb ? {text: hb.textContent, disabled: hb.disabled} : null, hereADisabled: ha ? ha.disabled : null, head: (document.querySelector('#detail h3') || {}).textContent, cards: document.querySelectorAll('#detail .card, #detail .estList .btn').length};`);
check('a landmark is added from the frame on screen', add.n === 1 && add.id === 'U1' && Math.abs(add.t - add.T) < 1e-3 && add.sel === 'U1' && /Test place/.test(add.head || ''), add);
check('it has a picture taken in the browser', add.img > 2000 && add.thumb === 1 && add.thumbPx > 0, {imgChars: add.img, thumbPx: add.thumbPx});
check('it is on the athletes\' tracks: one set by hand, the others estimated', add.byHand === 1 && add.solid === 1 && add.onTracks >= add.athletes * 0.8 && add.hollow === add.onTracks - 1 && add.cards === add.onTracks,
  {athletes: add.athletes, onTracks: add.onTracks, solid: add.solid, hollow: add.hollow});
check('"Set U1 here" is offered for the other athlete, not for the one it was defined on', !!add.hereB && !add.hereB.disabled && /Set U1 here/.test(add.hereB.text) && add.hereADisabled === true, add.hereB);

// ---- set it for the second athlete ----
const set = await run(`const est = mark('U1').hits[B.run.bib].t; await go(B, est + 0.5); const T = B.T(); btn('#plB .row button', 'Set U1 here').click(); await nap(700);
  const k = mark('U1'), h = k.hits[B.run.bib];
  return {est: +est.toFixed(3), T, t: h.t, by: h.by, img: (h.img || '').length, byHand: k.nYou, solid: document.querySelectorAll('#tracks .mo.sel.you').length, button: btn('#plB .row button', 'here').textContent,
    chips: [...document.querySelectorAll('#detail .mineList button')].map(b => b.textContent), youCards: document.querySelectorAll('#detail .card.q-you').length};`);
check('the landmark is set by hand for the second athlete', set.by === 'you' && Math.abs(set.t - set.T) < 1e-3 && Math.abs(set.T - set.est - 0.5) < 0.03 && set.byHand === 2 && set.solid === 2 && /Move U1 here/.test(set.button) && set.chips.length === 1 && set.youCards === 2, set);
const gap = await run(`const k = mark('U1'); [...document.querySelectorAll('#detail .card')].find(c => c.querySelector('b').textContent.trim().split(' ').pop() === String(A.run.bib)).click(); await nap(1800);
  const exact = (k.hits[A.run.bib].t - __sg.startOf(A.run)) - (k.hits[B.run.bib].t - __sg.startOf(B.run)), text = (document.querySelector('#plA .ov .g') || {}).textContent || '', m = /([+−±])(\\d+\\.\\d)/.exec(text);
  return {exact: +exact.toFixed(3), text, shown: m ? (m[1] === '−' ? -1 : 1) * +m[2] : null, dA: +(A.T() - k.hits[A.run.bib].t).toFixed(3), dB: +(B.T() - k.hits[B.run.bib].t).toFixed(3)};`);
check('where both athletes are set by hand, the gap shown is the exact one', gap.shown != null && Math.abs(gap.shown - gap.exact) <= 0.051 && Math.abs(gap.dA) < 0.03 && Math.abs(gap.dB) < 0.03, gap);

// ---- with a landmark selected, a click in the athlete list opens the athlete there ----
const list = await run(`const k = mark('U1'), row = [...document.querySelectorAll('#heads > *')].find(b => !b.classList.contains('A') && !b.classList.contains('B') && k.hits[+b.querySelector('.bib').textContent]), bib = +row.querySelector('.bib').textContent;
  row.click(); const t0 = Date.now(); while (Date.now() - t0 < 30000 && !(A.run.bib === bib && A.v.readyState >= 2 && !A.v.seeking)) await nap(100); await nap(900);
  return {bib, loaded: A.run.bib, kind: k.hits[bib].cls, dA: +(A.T() - k.hits[bib].t).toFixed(3), dB: +(B.T() - k.hits[B.run.bib].t).toFixed(3), sel: __sg.state().selId, link: __sg.state().link};`);
check('with a landmark selected, a click on an athlete in the list opens that athlete at the landmark', list.loaded === list.bib && Math.abs(list.dA) < 0.03 && Math.abs(list.dB) < 0.1 && list.sel === 'U1' && list.link === 'pos', list);

// ---- kept over a reload ----
await open();
const re = await p.evalJS(`({tourHidden: document.querySelector('#tour').hidden, n: __sg.myMarks().added.length, hits: Object.keys(__sg.myMarks().hits.U1 || {}).length, thumb: document.querySelectorAll('#thumbs .th.mine').length, save: document.querySelector('#saveState').textContent})`);
check('after a reload the landmark and both hand-set places are still there', re.n === 1 && re.hits === 2 && re.thumb === 1 && /2 landmark marks/.test(re.save), re);
check('the guide stays closed after it was closed once', re.tourHidden === true);

// ---- correct an automatic landmark for one athlete, then take the correction back ----
const fix = await run(`const k = __sg.marks().find(x => x.kind === 'auto' && (x.hits[A.run.bib] || {}).cls === 'ok'), t0 = k.hits[A.run.bib].t;
  [...document.querySelectorAll('#thumbs .th')].find(b => b.textContent.trim().startsWith(k.id + ' ')).click(); await nap(500);
  await go(A, t0 + 0.4); const T = A.T(); btn('#plA .row button', 'Set ' + k.id + ' here').click(); await nap(700);
  const h1 = mark(k.id).hits[A.run.bib], dot = document.querySelectorAll('#tracks .hit.sel.you').length, chips = [...document.querySelectorAll('#detail .mineList button')], txt = chips.map(c => c.textContent);
  if (chips[0]) chips[0].click(); await nap(700); const h2 = mark(k.id).hits[A.run.bib];
  return {id: k.id, t0, T, t1: h1.t, by1: h1.by, dot, txt, t2: h2.t, by2: h2.by || '', left: Object.keys(__sg.myMarks().hits)};`);
check('an automatic landmark can be set by hand for one athlete, and the correction taken back', fix.by1 === 'you' && Math.abs(fix.t1 - fix.T) < 1e-3 && Math.abs(fix.T - fix.t0 - 0.4) < 0.03 && fix.dot === 1 && fix.txt.length === 1 && Math.abs(fix.t2 - fix.t0) < 1e-6 && fix.by2 === '' && fix.left.join() === 'U1', fix);

// ---- delete ----
const del = await run(`document.querySelector('#thumbs .th.mine').click(); await nap(500); btn('#detail button', 'Delete this landmark').click(); await nap(600);
  return {n: __sg.myMarks().added.length, hits: Object.keys(__sg.myMarks().hits).length, thumb: document.querySelectorAll('#thumbs .th.mine').length, sel: __sg.state().selId,
    stored: localStorage.getItem('my-landmarks-v1:' + location.pathname.replace(/[^/]*$/, ''))};`);
check('the landmark can be deleted', del.n === 0 && del.hits === 0 && del.thumb === 0 && del.sel === null && !/U1/.test(del.stored || ''), del);

// ---- a video that fails to load (for example a 503) is tried again by itself ----
await p.evalJS(`localStorage.setItem('sg-whole-clip-v1', 'off')`); await open();      // streaming only, so the player is not on a downloaded copy
const retry = await run(`await go(A, __sg.startOf(A.run) + 12); const T = A.T(); A.v.src = 'clips/no-such-clip.mp4'; await nap(350); const box = document.querySelector('#plA .vmsg'), during = box.hidden ? '' : box.textContent;
  const t0 = Date.now(); while (Date.now() - t0 < 20000 && (A.v.error || A.v.readyState < 2 || A.v.seeking)) await nap(150); await nap(600);
  return {during, hiddenAfter: box.hidden, ready: A.v.readyState, back: +(A.T() - T).toFixed(3), src: A.v.currentSrc.split('/').pop()};`);
check('a video that fails to load is tried again by itself and comes back at the same place', /Trying again/.test(retry.during) && retry.hiddenAfter && retry.ready >= 2 && Math.abs(retry.back) < 0.03, retry);
await p.evalJS(`localStorage.removeItem('sg-whole-clip-v1')`);

check('no errors on the page', errs.length === 0, errs.slice(0, 4));
console.log(bad ? `FAIL: ${bad} check(s) failed` : 'PASS: guide, add, set, jump from the list, reload, correct, delete, retry');
p.close();
process.exit(bad ? 1 : 0);
