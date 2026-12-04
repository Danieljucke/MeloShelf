// Export the vector guides in a dedicated local Chromium test session.
// Start Chromium with its own disposable profile and remote-debugging port first.
// Usage: node scripts/export_screenshot_guides.mjs 19445
import fs from 'node:fs';
import path from 'node:path';
import {pathToFileURL} from 'node:url';
import crypto from 'node:crypto';
const port=Number(process.argv[2]);if(!Number.isInteger(port)||port<1024||port>65535)throw Error('Supply the isolated browser debug port');
const root=process.cwd(),prefix=pathToFileURL(path.join(root,'Assets/screenshots/v0.4.0/guides')+path.sep).href;
const preview=pathToFileURL(path.join(root,'README_PREVIEW.html')).href;
const pages=await(await fetch(`http://127.0.0.1:${port}/json`)).json();
const candidates=pages.filter(p=>p.type==='page'&&(p.url===preview||p.url.startsWith(prefix)));
if(candidates.length!==1)throw Error('Expected exactly one repository preview/guide tab in the isolated browser');
const socket=new WebSocket(candidates[0].webSocketDebuggerUrl);await new Promise((r,j)=>{socket.addEventListener('open',r,{once:true});socket.addEventListener('error',j,{once:true})});
let seq=0;const pending=new Map();socket.addEventListener('message',e=>{const a=JSON.parse(e.data),p=pending.get(a.id);if(p){pending.delete(a.id);a.error?p.reject(Error(a.error.message)):p.resolve(a.result)}});
const send=(method,params={})=>new Promise((resolve,reject)=>{const id=++seq,timer=setTimeout(()=>{pending.delete(id);reject(Error(`Timeout ${method}`))},15000);pending.set(id,{resolve:r=>{clearTimeout(timer);resolve(r)},reject:e=>{clearTimeout(timer);reject(e)}});socket.send(JSON.stringify({id,method,params}))});
const evaluate=async expression=>{const r=await send('Runtime.evaluate',{expression,returnByValue:true,awaitPromise:true});if(r.exceptionDetails)throw Error(JSON.stringify(r.exceptionDetails));return r.result.value};
const manifest=JSON.parse(fs.readFileSync('Assets/screenshots/v0.4.0/guides/manifest.json','utf8'));
const spec=JSON.parse(fs.readFileSync('Assets/screenshots/v0.4.0/callouts.json','utf8'));
const reports=[];
fs.mkdirSync('build/release-preparation',{recursive:true});
try{
 await send('Page.enable');
 for(const item of manifest){
  const url=pathToFileURL(path.resolve(item.file)).href;
  if(!url.startsWith(prefix))throw Error('Guide escaped the repository guide folder');
  await send('Emulation.setDeviceMetricsOverride',{width:item.width,height:item.height,deviceScaleFactor:1,mobile:false});
  await send('Page.navigate',{url});
  let ready=false;for(let i=0;i<100;i++){try{ready=await evaluate(`document.URL===${JSON.stringify(url)}&&document.readyState==='complete'`)}catch{}if(ready)break;await new Promise(r=>setTimeout(r,50))}
  if(!ready)throw Error('Guide did not finish loading');
  await evaluate('document.fonts.ready.then(()=>true)');
  const original=fs.readFileSync(item.original).toString('base64');
  // Draw the original decode directly, then the separate transparent vector layer.
  // A GPU viewport screenshot can introduce one-bit JPEG color-rounding changes.
  const png=await evaluate(`(async()=>{
   const load=async src=>{const image=new Image();image.src=src;await image.decode();return image};
   const copy=document.documentElement.cloneNode(true);copy.querySelector('image').remove();
   const xml=new XMLSerializer().serializeToString(copy),data=btoa(String.fromCharCode(...new TextEncoder().encode(xml)));
   const canvas=document.createElementNS('http://www.w3.org/1999/xhtml','canvas');canvas.width=${item.width};canvas.height=${item.height};
   const ctx=canvas.getContext('2d',{willReadFrequently:true});ctx.drawImage(await load('data:image/jpeg;base64,${original}'),0,0);
   ctx.drawImage(await load('data:image/svg+xml;base64,'+data),0,0);
   return canvas.toDataURL('image/png').split(',')[1];
  })()`);
  const name=path.basename(item.original,'.jpg'),callouts=spec.screens[name];
  const verification=await evaluate(`(async()=>{
   const load=async src=>{const i=new Image();i.src=src;await i.decode();return i};
   const rendered=await load('data:image/png;base64,${png}');
   const original=await load('data:image/jpeg;base64,${original}');
   const w=${item.width},h=${item.height},canvas=document.createElementNS('http://www.w3.org/1999/xhtml','canvas');canvas.width=w;canvas.height=h;
   const ctx=canvas.getContext('2d',{willReadFrequently:true});ctx.drawImage(original,0,0);const a=ctx.getImageData(0,0,w,h).data;
   ctx.clearRect(0,0,w,h);ctx.drawImage(rendered,0,0);const b=ctx.getImageData(0,0,w,h).data;
   const mask=new Uint8Array(w*h),mark=(x,y,width,height)=>{for(let yy=Math.max(0,Math.floor(y));yy<Math.min(h,Math.ceil(y+height));yy++)mask.fill(1,yy*w+Math.max(0,Math.floor(x)),yy*w+Math.min(w,Math.ceil(x+width)))};
   for(const c of ${JSON.stringify(callouts)}){const [x,y,width,height]=c.box,[cx,cy]=c.circle,[tx,ty]=c.tip;mark(x-5,y-5,width+10,height+10);mark(cx-23,cy-23,46,46);mark(Math.min(cx,tx)-6,Math.min(cy,ty)-6,Math.abs(cx-tx)+12,Math.abs(cy-ty)+12)}
   let checked=0,different=0,maxDelta=0;const samples=[];for(let i=0;i<w*h;i++)if(!mask[i]){checked++;const j=i*4;if(a[j]!==b[j]||a[j+1]!==b[j+1]||a[j+2]!==b[j+2]||a[j+3]!==b[j+3]){different++;maxDelta=Math.max(maxDelta,Math.abs(a[j]-b[j]),Math.abs(a[j+1]-b[j+1]),Math.abs(a[j+2]-b[j+2]));if(samples.length<5)samples.push({x:i%w,y:Math.floor(i/w),a:[...a.slice(j,j+4)],b:[...b.slice(j,j+4)]})}}
   return {checked_pixels:checked,different_pixels_outside_callouts:different,max_channel_delta:maxDelta,samples,viewport:[innerWidth,innerHeight],svg_bounds:[document.documentElement.getBoundingClientRect().width,document.documentElement.getBoundingClientRect().height],marker_labels:[...document.querySelectorAll('svg > text')].map(t=>t.textContent),width:rendered.width,height:rendered.height};
  })()`);
  if(verification.different_pixels_outside_callouts||verification.width!==item.width||verification.height!==item.height||verification.marker_labels.length!==item.callouts){fs.writeFileSync('build/release-preparation/guide-diagnostic.png',Buffer.from(png,'base64'));throw Error('Original UI pixel/marker verification failed '+JSON.stringify({file:item.file,...verification}))}
  const output=item.file.replace(/\.svg$/,'.png');fs.writeFileSync(output,Buffer.from(png,'base64'));
  reports.push({file:output,sha256:crypto.createHash('sha256').update(Buffer.from(png,'base64')).digest('hex'),...verification});
 }
 fs.writeFileSync('build/release-preparation/guide-render-validation.json',JSON.stringify(reports,null,2)+'\n');
 console.log(JSON.stringify({guides:reports.length,pixels_checked:reports.reduce((n,r)=>n+r.checked_pixels,0),changed_pixels_outside_callouts:0}));
}finally{
 await send('Page.navigate',{url:preview}).catch(()=>{});socket.close();
}
