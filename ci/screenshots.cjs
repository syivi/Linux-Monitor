const { execFileSync } = require('node:child_process');
const { chromium } = require('playwright');
const fs=require('node:fs'), assert=require('node:assert/strict'), path=require('node:path');
const root=path.resolve(__dirname, '..');
const stamp=()=>Math.floor(Date.now()/1000);
const GiB=1024**3, MiB=1024**2;
function metrics(){
 const ts=stamp(), recent=[];
 for(let j=0;j<=150;j++){
  const gauss=(offset,width)=>Math.exp(-(((j-offset)/width)**2));
  const read=(.14+.20*Math.sin(j*.28)**2+4.1*gauss(34,8)+5.1*gauss(87,6)+2.5*gauss(108,17)+3*gauss(149,5))*(1+.16*Math.sin(j*2.6)+.13*Math.sin(j*1.86));
  const write=(.13+.15*Math.sin(j*.35)**2+1.8*gauss(27,9)+2.1*gauss(60,9)+2*gauss(111,8)+.7*gauss(148,7))*(1+.15*Math.cos(j*2.41)+.23*Math.sin(j*1.2));
  const rx=1.6+4*gauss(21,10)+12*gauss(58,9)+1.4*Math.cos(j*.103)+7.1*gauss(119,12)+3.4*gauss(149,11);
  const tx=1+.8*Math.sin(j*.12)+2.2*gauss(41,12)+3.9*gauss(94,9)+1.2*gauss(148,14);
  recent.push([ts-300+j*2,read*MiB,write*MiB,rx*1e6,tx*1e6]);
 }
 const [,read,write,rx,tx]=recent.at(-1);
 return {ts,cpu:23.7,cores:8,load:[1.28,1.06,.82],memory:{total:16*GiB,used:6.42*GiB,percent:40.1},disk:{total:468*GiB,used:128*GiB,available:328*GiB,reserved:12*GiB,usable:456*GiB,percent:100*128/456,scope:'host'},disks:['nvme0n1'],interface:'eth0',io:{read,write,read_total:42.3*GiB,write_total:18.7*GiB},network:{rx,tx,rx_total:126.4*GiB,tx_total:31.8*GiB},uptime:436080,activity:{processes:182},hardware:{cpu_temp_c:42,cpu_power_w:9.3},recent};
}
function latency(){
 const end=stamp(), series={};
 ['1.1.1.1','8.8.8.8','google.com','bilibili.com'].forEach((name,i)=>{
 let seed=371+i*98; const r=()=>(seed=seed*16807%2147483647)/2147483647;
 series[name]=Array.from({length:2880},(_,n)=>{
  let v=[9,18,33,65][i]+[1.1,1.5,2.1,3.3][i]*(Math.sin(n*.011+.6*i)+.8*Math.cos(n*.024+2*i)+r()*1.4)+[5,7,12,15][i]*(Math.exp(-(((n-770)/90)**2))+Math.exp(-(((n-2100)/175)**2)))+(r()>.996?11:0);
  return [end-(2879-n)*30,n>0&&n%843===0?null:v];
 });
 });
 return {end,start:end-86400,interval:30,enabled:true,series}
}
// Render the real Lite templates from the same synthetic dashboard data.
function liteFixtures(){
 const sample=metrics();
 return JSON.parse(execFileSync('python3',['-B','-c',`
import app, json, sys
from monitor_api import page
sample, history = json.load(sys.stdin)
html = page.render(sample).decode()
sample['cpu'] = 44.2
sample['disk']['scope'] = 'system_only'
sample['disk']['total'] -= 100 * 1024**3
sample['disk']['available'] -= 100 * 1024**3
sample['disk']['usable'] -= 100 * 1024**3
sample['disk']['percent'] = 100 * sample['disk']['used'] / sample['disk']['usable']
refresh = page.render(sample).decode()
svg = page.latency(history).decode()
app.PING_ENABLED = False
print(json.dumps([html, refresh, svg, page.render(sample).decode()]))
`], {cwd:root, input: JSON.stringify([sample,latency()]), encoding:'utf8', maxBuffer:4*1024*1024}));
}
(async()=>{
const browser=await chromium.launch({channel:'chrome',headless:true,args:['--disable-gpu','--disable-gpu-compositing','--disable-background-networking','--disable-sync','--no-first-run']});
try{
 const ctx=await browser.newContext({viewport:{width:1440,height:1000},deviceScaleFactor:1,reducedMotion:'reduce',locale:'zh-CN',timezoneId:'UTC'});
 const page=await ctx.newPage();
 page.setDefaultTimeout(18000);
 let offline=false, errors=[];
 page.on('pageerror',e=>errors.push(e.message));
 page.on('console',m=>{if(m.type()==='error')errors.push(m.text())});
 await page.route('**/*',async route=>{
   const url=new URL(route.request().url());
   if(url.origin!=='http://monitor.test'){errors.push(url.origin);return route.abort()}
   const p=url.pathname;
   if(p==='/api/metrics')return route.fulfill({json:metrics()});
   if(p==='/api/ping')return route.fulfill({json:offline?{enabled:false,series:{}}:latency()});
   if(!['/','/app.js','/style.css','/logo.svg'].includes(p)){errors.push(p);return route.abort()}
   return route.fulfill({path:root+'/static'+(p==='/'?'/index.html':p)});
 });
 const open=async()=>{await page.goto('http://monitor.test/');await page.waitForSelector('.status.online');await page.waitForFunction(()=>document.querySelector('#cpu').textContent==='23.7%');};
 await open(); assert.equal(await page.locator("h1").textContent(), "Linux Monitor");
 for(const l of ['zh','en']){
  if(l==='en'){
   await page.locator('#langToggle').click();
   await open();
   assert.equal(await page.locator('html').getAttribute('lang'),'en');
  }
  await page.mouse.move(0,0);
  await page.waitForFunction(()=>document.querySelector('#historyNote').textContent.includes('2880'));
  assert.equal(await page.locator('#diskSource').textContent(),l==='zh'?'整机':'Host');
  assert.deepEqual(await page.locator('.storage span:last-child').allTextContents(),['468.0 GiB','128.0 GiB','328.0 GiB','12.0 GiB']);
  for(const width of [1440,1141,1024,768,620,428,390,360,320]){
   await page.setViewportSize({width,height:1000});
   await page.evaluate(()=>new Promise(ok=>requestAnimationFrame(()=>requestAnimationFrame(ok))));
   const sizes=await page.evaluate(()=>({w:document.body.scrollWidth,h:document.body.scrollHeight,clipped:[...document.querySelectorAll('.panel,.target,.detail,.pair,.loadgrid,.traffic-total,.ranges,.metricbody,.label')].filter(e=>e.scrollWidth>e.clientWidth+1).map(e=>[e.className,e.scrollWidth,e.clientWidth])}));
   console.log(l,width,sizes);
   assert(sizes.w<=width);
   assert(await page.locator('.storage').evaluate(el=>el.scrollWidth<=el.clientWidth+1));
   assert(await page.locator('.storage').evaluate(el=>[...el.children].every(row=>row.scrollWidth<=row.clientWidth+1)));
   if(width===1440||width===428){
    await page.setViewportSize({width,height:sizes.h});
    // Wait for the composited panels to repaint after expanding the viewport.
    await page.evaluate(async()=>{
      await document.fonts.ready;
      await new Promise(done=>requestAnimationFrame(()=>requestAnimationFrame(done)));
    });
    await page.screenshot({path:root+'/docs/images/'+(width===1440?'dashboard':'mobile')+'-'+l+'.png',animations:'disabled'});
   }
  }
  await page.setViewportSize({width:1440,height:1000});
 }
 await page.reload();await page.waitForSelector('.status.online');assert.equal(await page.locator('html').getAttribute('lang'),'en');
 for(const h of [1,6,24]){await page.locator('[data-hours="'+h+'"]').click();assert.equal(await page.locator('#ranges .active').getAttribute('data-hours'),String(h));}
 await page.locator('.target').first().click();assert.equal(await page.locator('.target.off').count(),1);
 await page.locator('#pingChart').hover();await page.waitForSelector('#tip:not([hidden])');
 offline=true;await open();await page.waitForSelector('#quality[hidden]',{state:'attached'});
 await page.locator('#langToggle').click();assert.equal(await page.locator('#quality').isVisible(),false);
 assert.deepEqual(errors,[]);
 await page.close();
 const lite=await ctx.newPage();
 lite.setDefaultTimeout(15000);
 const [first,refresh,svg,disabled]=liteFixtures();
 let count=0, ping=true;
 lite.on('pageerror',e=>errors.push(e.message));
 lite.on('console',m=>{if(m.type()==='error')errors.push(m.text())});
 await lite.route('**/*',async route=>{
   const url=new URL(route.request().url()), p=url.pathname;
   if(url.origin==='http://monitor.test'){
     if(p==='/')return route.fulfill({contentType:'text/html; charset=utf-8',body:ping?(count++===0?first:refresh):disabled});
     if(p==='/latency.svg'&&ping)return route.fulfill({contentType:'image/svg+xml',body:svg});
     if(p==='/view.js')return route.fulfill({path:root+'/monitor_api/view.js'});
     if(['/app.js','/style.css','/logo.svg'].includes(p))return route.fulfill({path:root+'/static'+p});
   }
   errors.push(url.pathname);
   return route.abort();
 });
 await lite.goto('http://monitor.test/');
 await lite.waitForSelector('#netChart svg');
 await lite.waitForFunction(()=>document.querySelector('#historyNote').textContent.includes('2880'));
 await lite.waitForFunction(()=>document.querySelector('#cpu').textContent==='44.2%');
 assert.equal(await lite.locator('#diskSize').textContent(),'368.0 GiB');
 assert.equal(await lite.locator('#diskSource').textContent(),'单卷');
 assert.equal(await lite.locator('#diskReserved').textContent(),'12.0 GiB');
 assert.equal(await lite.locator('#rx').textContent()!=='—',true);
 assert.equal(await lite.locator('#tx').textContent()!=='—',true);
 await lite.locator('#langToggle').click();
 assert.equal(await lite.locator('html').getAttribute('lang'),'en');
 assert.equal(await lite.locator('#diskSource').textContent(),'Single volume');
 await lite.setViewportSize({width:390,height:960});
 await lite.locator('[data-hours="6"]').click();
 assert.equal(await lite.locator('#ranges .active').textContent(),'6H');
 assert.equal(await lite.evaluate(()=>document.body.scrollWidth<=innerWidth),true);
 ping=false;
 await lite.reload();
 assert.equal(await lite.locator('#quality').isVisible(),false);
 assert.deepEqual(errors,[]);
 console.log('Verified both dashboards, chart controls, languages and Lite refresh without API access.');
}finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
