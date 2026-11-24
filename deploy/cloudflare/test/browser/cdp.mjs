// Minimal Chrome DevTools Protocol driver (Node 22: global fetch + WebSocket).
import fs from 'node:fs';

export async function connect(port = 9333) {
  const list = await (await fetch(`http://127.0.0.1:${port}/json/list`)).json();
  let target = list.find(t => t.type === 'page');
  if (!target) target = await (await fetch(`http://127.0.0.1:${port}/json/new?about:blank`, {method: 'PUT'})).json();
  const ws = new WebSocket(target.webSocketDebuggerUrl);
  await new Promise((res, rej) => { ws.onopen = res; ws.onerror = () => rej(new Error('websocket failed')); });
  let id = 0;
  const pending = new Map(), listeners = [];
  ws.onmessage = ev => {
    const m = JSON.parse(ev.data);
    if (m.id && pending.has(m.id)) {
      const {res, rej} = pending.get(m.id); pending.delete(m.id);
      if (m.error) rej(new Error(m.error.message)); else res(m.result);
    } else if (m.method) listeners.forEach(f => f(m));
  };
  const send = (method, params = {}) => new Promise((res, rej) => {
    const i = ++id; pending.set(i, {res, rej}); ws.send(JSON.stringify({id: i, method, params}));
  });
  const on = f => listeners.push(f);
  const sleep = ms => new Promise(r => setTimeout(r, ms));
  for (const d of ['Page', 'Runtime', 'Network', 'Log']) await send(d + '.enable');
  await send('Network.setCacheDisabled', {cacheDisabled: true});
  const evalJS = async expr => {
    const r = await send('Runtime.evaluate', {expression: expr, awaitPromise: true, returnByValue: true});
    if (r.exceptionDetails) throw new Error(r.exceptionDetails.exception?.description || r.exceptionDetails.text);
    return r.result.value;
  };
  const nav = async url => {
    const loaded = new Promise(res => { const f = m => { if (m.method === 'Page.loadEventFired') { listeners.splice(listeners.indexOf(f), 1); res(); } }; listeners.push(f); });
    const r = await send('Page.navigate', {url});
    if (r.errorText) throw new Error('navigate: ' + r.errorText);
    await Promise.race([loaded, sleep(45000).then(() => { throw new Error('load timeout ' + url); })]);
  };
  const waitFor = async (expr, ms = 15000, step = 200) => {
    const t0 = Date.now();
    while (Date.now() - t0 < ms) { try { if (await evalJS(expr)) return true; } catch (e) {} await sleep(step); }
    return false;
  };
  const shot = async path => { const r = await send('Page.captureScreenshot', {format: 'png'}); fs.writeFileSync(path, Buffer.from(r.data, 'base64')); };
  const click = async (x, y) => {
    await send('Input.dispatchMouseEvent', {type: 'mouseMoved', x, y});
    await send('Input.dispatchMouseEvent', {type: 'mousePressed', x, y, button: 'left', clickCount: 1});
    await send('Input.dispatchMouseEvent', {type: 'mouseReleased', x, y, button: 'left', clickCount: 1});
  };
  const key = async (k, code, vk, modifiers = 0) => {
    await send('Input.dispatchKeyEvent', {type: 'keyDown', key: k, code, windowsVirtualKeyCode: vk, modifiers});
    await send('Input.dispatchKeyEvent', {type: 'keyUp', key: k, code, windowsVirtualKeyCode: vk, modifiers});
  };
  return {send, on, evalJS, nav, waitFor, shot, click, key, sleep, close: () => ws.close()};
}
