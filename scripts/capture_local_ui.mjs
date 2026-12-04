// Local Chromium DevTools screenshot helper for Windows acceptance. No npm dependency.
import fs from 'node:fs';

const [port, appUrl, expression, output] = process.argv.slice(2);
if (!port || !appUrl || !expression || !output)
  throw Error('Usage: node capture_local_ui.mjs debug-port app-url expression output.png');
let target;
for (let attempt = 0; attempt < 80; attempt++) {
  try {
    const pages = await (await fetch(`http://127.0.0.1:${port}/json`)).json();
    target = pages.find(page => page.type === 'page');
    if (target) break;
  } catch {}
  await new Promise(resolve => setTimeout(resolve, 100));
}
if (!target) throw Error('No local application tab exposed by Chromium');
const socket = new WebSocket(target.webSocketDebuggerUrl);
await new Promise((resolve, reject) => {
  socket.addEventListener('open', resolve, {once: true});
  socket.addEventListener('error', reject, {once: true});
});
let next = 1;
const pending = new Map();
socket.addEventListener('message', event => {
  const answer = JSON.parse(event.data);
  const waiter = pending.get(answer.id);
  if (waiter) {
    pending.delete(answer.id);
    answer.error ? waiter.reject(Error(answer.error.message)) : waiter.resolve(answer.result);
  }
});
function send(method, params = {}) {
  const id = next++;
  return new Promise((resolve, reject) => {
    pending.set(id, {resolve, reject});
    socket.send(JSON.stringify({id, method, params}));
  });
}
await send('Page.enable');
await send('Runtime.enable');
await send('Page.navigate', {url: appUrl});
await new Promise(resolve => setTimeout(resolve, 1800));
const result = await send('Runtime.evaluate', {expression, returnByValue: true, awaitPromise: true});
if (result.exceptionDetails) throw Error('Page expression failed: ' + JSON.stringify(result.exceptionDetails));
await new Promise(resolve => setTimeout(resolve, 500));
const screenshot = await send('Page.captureScreenshot', {format: 'png', captureBeyondViewport: false});
fs.writeFileSync(output, Buffer.from(screenshot.data, 'base64'));
console.log(JSON.stringify({output, evaluated: result.result.value}));
socket.close();
