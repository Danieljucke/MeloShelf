// Capture the local application at release review sizes without an external browser service.
import fs from 'node:fs';

const [port, appUrl, outputDir] = process.argv.slice(2);
if (!port || !appUrl || !outputDir) throw Error('Usage: node audit_ui_spacing.mjs debug-port app-url output-dir');
fs.mkdirSync(outputDir, {recursive: true});
let target;
for (let i = 0; i < 80; i++) {
  try {
    target = (await (await fetch(`http://127.0.0.1:${port}/json`)).json()).find(p => p.type === 'page');
    if (target) break;
  } catch {}
  await new Promise(resolve => setTimeout(resolve, 100));
}
if (!target) throw Error('Chrome DevTools page unavailable');
const socket = new WebSocket(target.webSocketDebuggerUrl);
await new Promise((resolve, reject) => {
  socket.addEventListener('open', resolve, {once: true});
  socket.addEventListener('error', reject, {once: true});
});
let next = 0;
const pending = new Map();
socket.addEventListener('message', event => {
  const response = JSON.parse(event.data);
  if (!pending.has(response.id)) return;
  const {resolve, reject} = pending.get(response.id);
  pending.delete(response.id);
  response.error ? reject(Error(response.error.message)) : resolve(response.result);
});
function send(method, params = {}) {
  const id = ++next;
  return new Promise((resolve, reject) => {
    pending.set(id, {resolve, reject});
    socket.send(JSON.stringify({id, method, params}));
  });
}
async function evaluate(expression) {
  const result = await send('Runtime.evaluate', {expression, returnByValue: true, awaitPromise: true});
  if (result.exceptionDetails) throw Error(JSON.stringify(result.exceptionDetails));
  return result.result.value;
}
await send('Page.enable');
await send('Runtime.enable');
await send('Page.navigate', {url: appUrl});
await new Promise(resolve => setTimeout(resolve, 1700));
const reports = [];
if (process.env.ONLY_ZOOM !== '1') {
for (const width of [320, 375, 390, 768, 1280]) {
  await send('Emulation.setDeviceMetricsOverride', {width, height: 900, deviceScaleFactor: 1, mobile: width === 375});
  for (const theme of ['light', 'dark']) {
    await evaluate(`document.documentElement.dataset.theme=${JSON.stringify(theme)}`);
    for (const view of ['home', 'library', 'artist', 'needs', 'settings', 'sorting', 'backup']) {
      const route = view === 'artist' ? 'artist/'+encodeURIComponent(process.env.MELOSHELF_UI_ARTIST || '') :
        view === 'backup' || view === 'sorting' ? 'settings' : view;
      await evaluate(`location.hash=${JSON.stringify('#' + route)}`);
      await new Promise(resolve => setTimeout(resolve, 350));
      if(view==='artist' && process.env.MELOSHELF_UI_ARTIST) {
        let loaded=false;
        for(let attempt=0;attempt<300;attempt++) {
          loaded=await evaluate("!document.querySelector('#artistAlbums .artist-skeleton') && !!document.querySelector('#artistAlbums .trk')");
          if(loaded)break;
          await new Promise(resolve=>setTimeout(resolve,200));
        }
        if(!loaded)throw Error('The populated artist fixture did not finish loading');
      }
      if (view === 'library') await evaluate("document.getElementById('libraryHealth').open=true");
      if (view === 'settings') await evaluate("document.getElementById('previewWorkTitle').scrollIntoView({block:'center'})");
      if (view === 'sorting') await evaluate("document.getElementById('certainty').scrollIntoView({block:'center'})");
      if (view === 'backup') await evaluate("document.querySelector('[data-i18n=\"set.backup.title\"]').scrollIntoView({block:'start'})");
      const metrics = await evaluate(`(() => {
        const visible = e => { const r=e.getBoundingClientRect(); return r.width>0 && r.height>0 && getComputedStyle(e).visibility!=='hidden' };
        const overflowing=[...document.querySelectorAll('button,input,.card,.modal,.toast')].filter(visible)
          .filter(e=>{const r=e.getBoundingClientRect();return r.left < -1 || r.right > innerWidth + 1})
          .map(e=>({tag:e.tagName,id:e.id,left:Math.round(e.getBoundingClientRect().left),right:Math.round(e.getBoundingClientRect().right)}));
        const ids=['healthRoot','healthStart','healthProgress','previewWorkTitle','previewWorkSummary','clearPreviewWork'];
        const boxes=Object.fromEntries(ids.map(id=>{const e=document.getElementById(id);const r=e.getBoundingClientRect();return [id,{top:Math.round(r.top),bottom:Math.round(r.bottom),left:Math.round(r.left)}]}));
        const header=document.querySelector('.sidebar').getBoundingClientRect();
        const logo=document.querySelector('.brand-mark').getBoundingClientRect();
        const menu=document.querySelector('.sidebar .menu-btn').getBoundingClientRect();
        const segmented=[...document.querySelectorAll('#certainty .seg-btn')].map(e=>{
          const r=e.getBoundingClientRect(), s=getComputedStyle(e);
          return {width:Math.round(r.width),height:Math.round(r.height),paddingLeft:s.paddingLeft,paddingRight:s.paddingRight,
            paddingTop:s.paddingTop,paddingBottom:s.paddingBottom,clipped:e.scrollHeight>e.clientHeight+1 || e.scrollWidth>e.clientWidth+1};
        });
        return {width:innerWidth,scrollWidth:document.documentElement.scrollWidth,overflowing,boxes,
          header:{height:Math.round(header.height),padding:getComputedStyle(document.querySelector('.sidebar')).padding,
            logo:{width:Math.round(logo.width),height:Math.round(logo.height),top:Math.round(logo.top)},
            menu:{width:Math.round(menu.width),height:Math.round(menu.height),top:Math.round(menu.top)}},segmented};
      })()`);
      const filename = `${view}-${theme}-${width}.png`;
      const shot = await send('Page.captureScreenshot', {format: 'png', captureBeyondViewport: false});
      fs.writeFileSync(`${outputDir}/${filename}`, Buffer.from(shot.data, 'base64'));
      reports.push({view, theme, requestedWidth: width, filename, ...metrics});
    }
  }
}
}
const zoomReports=[];
for(const width of [320,375,390,768]) {
  await send('Emulation.setDeviceMetricsOverride', {width:Math.floor(width/2),height:450,deviceScaleFactor:2,mobile:false});
  for(const theme of ['light','dark']) {
    await evaluate(`(() => { document.documentElement.dataset.theme=${JSON.stringify(theme)};
      location.hash='#settings';
      const buttons=[...document.querySelectorAll('#certainty .seg-btn')];
      buttons[0].textContent='Sehr sicher auch bei langen Namen';
      buttons[1].textContent='Sicher (empfohlen für diese Sammlung)';
      buttons[2].textContent='Vielleicht sicher'; buttons[2].disabled=true; buttons[1].focus();
    })()`);
    await new Promise(resolve=>setTimeout(resolve,300));
    await evaluate("document.getElementById('certainty').scrollIntoView({block:'center'})");
    await new Promise(resolve=>setTimeout(resolve,100));
    const metrics=await evaluate(`(() => ({width:innerWidth,scrollWidth:document.documentElement.scrollWidth,
      overflowing:[...document.querySelectorAll('.sidebar *,section.on *')].filter(e=>{const r=e.getBoundingClientRect(),s=getComputedStyle(e);return s.display!=='none'&&r.width>0&&r.right>innerWidth+1}).slice(0,12).map(e=>({tag:e.tagName,id:e.id,className:typeof e.className==='string'?e.className:'',right:Math.round(e.getBoundingClientRect().right)})),
      buttons:[...document.querySelectorAll('#certainty .seg-btn')].map(e=>{
        const r=e.getBoundingClientRect(),s=getComputedStyle(e);
        return {width:Math.round(r.width),height:Math.round(r.height),padding:s.padding,
          clipped:e.scrollHeight>e.clientHeight+1||e.scrollWidth>e.clientWidth+1};})}))()`);
    const filename=`sorting-zoom200-${theme}-${width}.png`;
    const shot=await send('Page.captureScreenshot',{format:'png',captureBeyondViewport:false});
    fs.writeFileSync(`${outputDir}/${filename}`,Buffer.from(shot.data,'base64'));
    zoomReports.push({width,theme,filename,...metrics});
    if(new Set(metrics.buttons.map(b=>b.height)).size!==1) {
      throw Error('Wrapped segmented options must keep equal heights: '+JSON.stringify({width,theme,buttons:metrics.buttons}));
    }
  }
}
fs.writeFileSync(`${outputDir}/zoom-audit.json`,JSON.stringify(zoomReports,null,2));
fs.writeFileSync(`${outputDir}/audit.json`, JSON.stringify(reports, null, 2));
const headerProblems=[];
for(const width of [320,375,390]) for(const theme of ['light','dark']) {
  const subset=reports.filter(r=>r.requestedWidth===width && r.theme===theme);
  if(new Set(subset.map(r=>JSON.stringify(r.header))).size!==1) headerProblems.push({width,theme,headers:subset.map(r=>({view:r.view,...r.header}))});
}
console.log(JSON.stringify({screenshots: reports.length,
  overflow: reports.filter(r=>r.scrollWidth>r.width || r.overflowing.length).map(r=>({view:r.view,theme:r.theme,width:r.width,scrollWidth:r.scrollWidth,items:r.overflowing})),
  clippedSegments:reports.filter(r=>r.segmented.some(s=>s.clipped)).map(r=>({view:r.view,theme:r.theme,width:r.width,segmented:r.segmented})),
  headerProblems,zoom200Problems:zoomReports.filter(r=>r.scrollWidth>r.width||r.overflowing.length||r.buttons.some(b=>b.clipped))}));
socket.close();
