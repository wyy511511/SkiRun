// Start correction on the hosted, read-only site, in a real (headless) Chrome: set a start one second late, see the page
// update, reload (the correction is kept in this browser), reset, reload again.
// usage: node calib-check.mjs <page-url> [debug-port]      e.g. https://host/downhill/
import {connect} from './cdp.mjs';
const base = process.argv[2]; const p = await connect(Number(process.argv[3] || 9333)); const errs = [];
p.on(m => { if (m.method === 'Runtime.exceptionThrown') errs.push(m.params.exceptionDetails.exception?.description || m.params.exceptionDetails.text);
  if (m.method === 'Runtime.consoleAPICalled' && m.params.type === 'error') errs.push(m.params.args.map(a => a.value ?? a.description).join(' ')); });
await p.send('Emulation.setDeviceMetricsOverride', {width: 1500, height: 1000, deviceScaleFactor: 1, mobile: false});
const open = async () => { await p.nav('about:blank'); await p.nav(base); await p.waitFor(`window.__sg && __sg.players.A.v.readyState >= 2`, 40000); await p.evalJS(`__sg.tour.close()`); };
const snap = () => p.evalJS(`(() => { const A = __sg.players.A, r = A.run; return {bib: r.bib, start: +__sg.startOf(r).toFixed(3), chip: document.querySelector('#plA .startRow .chip').textContent,
  row: [...document.querySelectorAll('#heads > *')].find(b => b.classList.contains('A')).querySelector('.chip').textContent, time: document.querySelector('#plA .ov .t').textContent,
  save: document.querySelector('#saveState').textContent, gap: (document.querySelector('#plA .ov .g') || {}).textContent || ''}; })()`);
const btn = name => p.evalJS(`(async () => { const b = [...document.querySelectorAll('#plA .startRow button')].find(x => x.textContent.includes(${JSON.stringify(name)})); const dis = b.disabled; b.click(); await new Promise(r => setTimeout(r, 500)); return {found: !!b, disabled: dis}; })()`);
await open();
await p.evalJS(`localStorage.removeItem('start-checks-v2:' + location.pathname.replace(/[^/]*$/, ''))`); await open();
const s0 = await snap(); console.log('before      ', JSON.stringify(s0));
await p.evalJS(`(async () => { const A = __sg.players.A; A.el.dispatchEvent(new PointerEvent('pointerdown', {bubbles: true})); const w = new Promise(r => A.v.addEventListener('seeked', r, {once: true})); A.seekT(__sg.startOf(A.run) + 1.0); await w; await new Promise(r => setTimeout(r, 400)); })()`);
console.log('click set   ', JSON.stringify(await btn('Set start here')));
const s1 = await snap(); console.log('after set   ', JSON.stringify(s1));
await open(); const s2 = await snap(); console.log('after reload', JSON.stringify(s2));
console.log('click reset ', JSON.stringify(await btn('Reset')));
const s3 = await snap(); console.log('after reset ', JSON.stringify(s3));
await open(); const s4 = await snap(); console.log('reload again', JSON.stringify(s4));
const ok = Math.abs(s1.start - (s0.start + 1.0)) < 0.02 && s1.chip === 'set by you' && s1.row.startsWith('set by you') && Math.abs(s2.start - s1.start) < 1e-6 && s2.chip === 'set by you' && Math.abs(s3.start - s0.start) < 1e-6 && s3.chip === s0.chip && Math.abs(s4.start - s0.start) < 1e-6;
console.log(ok ? 'PASS: set, persist over reload, reset' : 'FAIL', '| errors:', errs.length ? errs.slice(0, 3) : 'none');
p.close();
process.exit(ok ? 0 : 1);
