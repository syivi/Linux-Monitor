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
 return {ts,cpu:23.7,cores:8,load:[1.28,1.06,.82],memory:{total:16*GiB,used:6.42*GiB,percent:40.1},disk:{total:468*GiB,used:128*GiB,available:340*GiB,percent:27.4},disks:['nvme0n1'],interface:'eth0',io:{read,write,read_total:42.3*GiB,write_total:18.7*GiB},network:{rx,tx,rx_total:126.4*GiB,tx_total:31.8*GiB},uptime:436080,activity:{processes:182},hardware:{cpu_temp_c:42,cpu_power_w:9.3},recent};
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
(async()=>{
const browser=await chromium.launch({channel:'chrome',headless:true,args:['--disable-background-networking','--disable-sync','--no-first-run']});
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
  if(l==='en')await page.locator('#langToggle').click();
  await page.mouse.move(0,0);
  await page.waitForFunction(()=>document.querySelector('#historyNote').textContent.includes('2880'));
  for(const width of [1440,1141,1024,768,620,390,360,320]){
   await page.setViewportSize({width,height:1000});
   await page.evaluate(()=>new Promise(ok=>requestAnimationFrame(()=>requestAnimationFrame(ok))));
   const sizes=await page.evaluate(()=>({w:document.body.scrollWidth,h:document.body.scrollHeight,clipped:[...document.querySelectorAll('.panel,.target,.detail,.pair,.loadgrid,.traffic-total,.ranges,.metricbody,.label')].filter(e=>e.scrollWidth>e.clientWidth+1).map(e=>[e.className,e.scrollWidth,e.clientWidth])}));
   console.log(l,width,sizes);
   assert(sizes.w<=width);
   if(width===1440||width===390)await page.setViewportSize({width,height:sizes.h});
   if(width===1440||width===390)await page.screenshot({path:root+'/docs/images/'+(width===1440?'dashboard':'mobile')+'-'+l+'.png',fullPage:true,animations:'disabled'});
  }
  await page.setViewportSize({width:1440,height:1000});
 }
 await page.reload();await page.waitForSelector('.status.online');assert.equal(await page.locator('html').getAttribute('lang'),'en');
 for(const h of [1,6,24]){await page.locator('[data-hours="'+h+'"]').click();assert.equal(await page.locator('#ranges .active').getAttribute('data-hours'),String(h));}
 await page.locator('.target').first().click();assert.equal(await page.locator('.target.off').count(),1);
 await page.locator('#pingChart').hover();await page.waitForSelector('#tip:not([hidden])');
 offline=true;await open();await page.waitForSelector('#quality[hidden]',{state:'attached'});
 await page.locator('#langToggle').click();assert.equal(await page.locator('#quality').isVisible(),false);
 assert.deepEqual(errors,[]);console.log('OK: languages, persistence, chart controls, tooltip, probes off, no external requests.');
}finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
