import assert from 'node:assert/strict';
import { readFile, readdir, readlink } from 'node:fs/promises';
import path from 'node:path';
import { Miniflare } from 'miniflare';
const root=path.resolve(process.argv[2]);
const manifest=JSON.parse(await readFile(path.join(root,'manifest.json'),'utf8'));
const modulesRoot=path.join(root,'modules');
const start=performance.now();
let outbound=0;
const mf=new Miniflare({
  modules:true,modulesRoot,modulesRules:[{type:'ESModule',include:['**/*.js','**/*.mjs']}],
  scriptPath:path.join(modulesRoot,manifest.entry),host:'127.0.0.1',port:0,cf:false,
  compatibilityDate:manifest.compatibilityDate,bindings:{GROUP:'test'},
  outboundService:()=>{outbound++; return new Response(null,{status:403});}
});
try {
  const url=await mf.ready, readyMs=performance.now()-start;
  const endpoint=new URL('/summary',url);
  async function check() {
    const r=await fetch(endpoint,{method:'POST',body:JSON.stringify({text:'e\u0301🌊'})});
    assert.equal(r.status,200);
    assert.deepEqual(await r.json(),{label:'本地样例',text:'é🌊',length:2,group:'test'});
  }
  const t=performance.now();await check(); const firstMs=performance.now()-t;
  for (let i=0;i<8;i++) await Promise.all(Array.from({length:8},check));
  for (const [route,init,status] of [['/other',{},404],['/summary',{},405],['/summary',{method:'POST',body:'{'},400]]) {
    const r=await fetch(new URL(route,url),init);assert.equal(r.status,status);await r.text();
  }
  assert.equal(outbound,0);
  const children=[];
  for (const pid of await readdir('/proc').catch(()=>[])) {
    if (!/^\d+$/.test(pid)) continue;
    const stat=await readFile('/proc/'+pid+'/status','utf8').catch(()=>'');
    if (Number(stat.match(/^PPid:\s+(\d+)$/m)?.[1])!==process.pid) continue;
    if (path.basename(await readlink('/proc/'+pid+'/exe').catch(()=>''))!=='workerd') continue;
    const rss=stat.match(/^VmRSS:\s+(\d+) kB$/m);
    if (rss) children.push(Number(rss[1]));
  }
  console.log(JSON.stringify({runtime:'workerd',readyMs,firstMs,requests:68,outbound,workerdRssKiB:children.length===1?children[0]:null,controllerRssKiB:process.memoryUsage.rss()/1024}));
} finally { await mf.dispose(); }
