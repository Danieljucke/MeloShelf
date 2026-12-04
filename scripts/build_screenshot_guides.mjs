// Documentation-only vector diagrams layered over unmodified native screenshot bytes.
// Run with Node 22+: node scripts/build_screenshot_guides.mjs
import fs from 'node:fs';
import path from 'node:path';
import crypto from 'node:crypto';
const folder='Assets/screenshots/v0.4.0';
const spec=JSON.parse(fs.readFileSync(`${folder}/callouts.json`,'utf8'));
const output=`${folder}/guides`;fs.mkdirSync(output,{recursive:true});
const escape=s=>s.replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;').replaceAll('"','&quot;');
function jpegSize(data){
 for(let i=2;i<data.length;){
  if(data[i]!==255){i++;continue}
  const marker=data[i+1];i+=2;if(marker===216||marker===217)continue;
  const length=data.readUInt16BE(i);
  if([192,193,194].includes(marker))return [data.readUInt16BE(i+5),data.readUInt16BE(i+3)];
  i+=length;
 }
 throw Error('Invalid JPEG');
}
const manifest=[];
for(const [name,items] of Object.entries(spec.screens)){
 const bytes=fs.readFileSync(`${folder}/${name}.jpg`),[width,height]=jpegSize(bytes);
 const labels=items.map((item,i)=>`${i+1}. ${item.text}`).join(' ');
 const parts=[`<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" width="${width}" height="${height}" viewBox="0 0 ${width} ${height}" role="img" aria-labelledby="title desc">`,
 `<title id="title">MeloShelf ${escape(name)}: numbered guide</title><desc id="desc">${escape(labels)} Pink annotations explain this original native capture; they are not application controls.</desc>`,
 `<image width="${width}" height="${height}" xlink:href="data:image/jpeg;base64,${bytes.toString('base64')}"/>`];
 for(const [i,item] of items.entries()){
  const [x,y,w,h]=item.box,[cx,cy]=item.circle,[tx,ty]=item.tip;
  if(x<0||y<0||x+w>width||y+h>height||cx<18||cy<18||cx+18>width||cy+18>height)throw Error(`Out of bounds: ${name} ${i+1}`);
  const dx=tx-cx,dy=ty-cy,len=Math.hypot(dx,dy),ux=dx/len,uy=dy/len;
  if(len<25)throw Error('Callout arrow too short');
  const sx=cx+ux*20,sy=cy+uy*20,ex=tx-ux*8,ey=ty-uy*8;
  const arrow=`${tx},${ty} ${ex-uy*4.5},${ey+ux*4.5} ${ex+uy*4.5},${ey-ux*4.5}`;
  parts.push(`<g fill="none" stroke="${spec.color}" stroke-width="2.75"><rect x="${x}" y="${y}" width="${w}" height="${h}" rx="12"/><path d="M ${sx} ${sy} L ${ex} ${ey}" stroke-linecap="round"/></g>`,
   `<polygon points="${arrow}" fill="${spec.color}"/>`,
   `<circle cx="${cx}" cy="${cy}" r="18" fill="${spec.color}" stroke="white" stroke-width="2"/>`,
   `<text x="${cx}" y="${cy}" dy=".35em" text-anchor="middle" fill="white" font-family="Segoe UI,Arial,sans-serif" font-size="20" font-weight="700">${i+1}</text>`);
 }
 parts.push('</svg>');const svg=parts.join('\n');
 const file=`${output}/${name}-guide.svg`;fs.writeFileSync(file,svg);
 const original=svg.match(/base64,([^"]+)/)[1];
 if(!Buffer.from(original,'base64').equals(bytes))throw Error('Original capture was changed');
 manifest.push({file,width,height,original:`${folder}/${name}.jpg`,original_sha256:crypto.createHash('sha256').update(bytes).digest('hex'),callouts:items.length});
}
fs.writeFileSync(`${output}/manifest.json`,JSON.stringify(manifest,null,2)+'\n');
console.log(JSON.stringify({guides:manifest.length,markers:manifest.reduce((n,item)=>n+item.callouts,0),original_bytes_preserved:true}));
